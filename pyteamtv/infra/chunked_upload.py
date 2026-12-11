"""Chunked, resumable video uploads to TeamTV's upload service."""
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, List, Optional

import requests

logger = logging.getLogger(__name__)


class UploadError(Exception):
    pass


class ChunkedUpload(object):
    def __init__(
        self,
        upload_url: str,
        api_base: str,
        token: str,
        resource_group_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        state_file: Optional[str] = None,
        parallel: int = 4,
        retries: int = 60,
        retry_delay: int = 30,
        session: Optional[requests.Session] = None,
    ):
        self.upload_url = upload_url.rstrip("/")
        self.api_base = api_base.rstrip("/")
        self.token = token
        self.resource_group_id = resource_group_id
        self.tenant_id = tenant_id
        self.state_file = state_file
        self.parallel = max(1, int(parallel))
        self.retries = retries
        self.retry_delay = retry_delay
        self.session = session or requests.Session()

    # --- requests -----------------------------------------------------------------------------------

    def _call(
        self, method: str, path: str, body: Optional[dict] = None, auth: bool = False
    ):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = f"Bearer {self.token}"
        for attempt in range(self.retries + 1):
            try:
                response = self.session.request(
                    method,
                    self.upload_url + path,
                    data=json.dumps(body) if body is not None else None,
                    headers=headers,
                    timeout=(30, 120),
                )
            except requests.RequestException:
                if attempt == self.retries:
                    raise
                logger.warning(
                    "%s %s failed, retrying in %ss",
                    method,
                    path,
                    self.retry_delay,
                    exc_info=True,
                )
                time.sleep(self.retry_delay)
                continue
            if response.status_code >= 500 and attempt < self.retries:
                logger.warning(
                    "%s %s: HTTP %s, retrying in %ss",
                    method,
                    path,
                    response.status_code,
                    self.retry_delay,
                )
                time.sleep(self.retry_delay)
                continue
            return response
        raise UploadError(f"{method} {path}: no answer")  # not reached

    def _json(self, response: requests.Response) -> dict:
        if response.status_code >= 400:
            raise UploadError(
                f"{response.request.method} {response.url.split('?')[0]}: "
                f"HTTP {response.status_code}: {response.text[:500]}"
            )
        return response.json()

    def create(
        self,
        sporting_event_id: str,
        file_paths: List[str],
        data_sporting_event_id: Optional[str] = None,
        clock_id: Optional[str] = None,
        workflow: str = "standard",
        video: Optional[dict] = None,
    ) -> dict:
        """`video`: the video's fields: `videoId` (upload into that existing video) or `tags` and
        `description` (on the new one), and `skipTranscoding`."""
        body = {
            "workflow": workflow,
            "apiBase": self.api_base,
            "resourceGroupId": self.resource_group_id,
            "tenantId": self.tenant_id,
            "sportingEventId": sporting_event_id,
            "files": [
                {"name": os.path.basename(p), "size": os.path.getsize(p)}
                for p in file_paths
            ],
        }
        if data_sporting_event_id:
            body["dataSportingEventId"] = data_sporting_event_id
        if clock_id:
            body["clockId"] = clock_id
        body.update({k: v for k, v in (video or {}).items() if v})
        return self._json(self._call("POST", "/uploads", body, auth=True))

    def status(self, upload_id: str, secret: str) -> dict:
        return self._json(
            self.session.get(
                f"{self.upload_url}/uploads/{upload_id}",
                params={"secret": secret},
                timeout=(30, 60),
            )
        )

    # --- the upload -----------------------------------------------------------------------------------

    def upload(
        self,
        sporting_event_id: str,
        file_paths: List[str],
        data_sporting_event_id: Optional[str] = None,
        clock_id: Optional[str] = None,
        workflow: str = "standard",
        progress: Optional[Callable[[str, int, int], None]] = None,
        video: Optional[dict] = None,
    ) -> dict:
        """Uploads the files (or continues an earlier upload of them from the state file) and returns the
        upload's status, with the `videoId`. `video`: see `create` (not used when continuing).
        """
        files = self._files(file_paths)
        state = self._load_state(sporting_event_id, files)
        resumed = state is not None
        if state is None:
            created = self.create(
                sporting_event_id,
                file_paths,
                data_sporting_event_id,
                clock_id,
                workflow,
                video,
            )
            state = {
                "uploadId": created["uploadId"],
                "secret": created["secret"],
                "sportingEventId": sporting_event_id,
                "files": [
                    dict(f, fileId=c["fileId"], parts=c["parts"])
                    for f, c in zip(files, created["files"])
                ],
            }
            self._save_state(state)
            logger.info(
                "Upload %s created for sportingEvent %s",
                state["uploadId"],
                sporting_event_id,
            )
        else:
            logger.info("Continuing upload %s", state["uploadId"])

        for f in state["files"]:
            if f.get("complete"):
                continue
            self._upload_file(state, f, reissue=resumed, progress=progress)
            f["complete"] = True
            self._save_state(state)

        result = self.status(state["uploadId"], state["secret"])
        result["uploadId"] = state["uploadId"]
        return result

    def _upload_file(self, state: dict, f: dict, reissue: bool, progress=None):
        upload_id, secret = state["uploadId"], state["secret"]
        body = {"secret": secret, "fileId": f["fileId"]}
        stuck = 0
        while True:
            answer = self._json(
                self._call(
                    "POST",
                    f"/uploads/{upload_id}/parts",
                    dict(body, reissue=True) if reissue else body,
                )
            )
            reissue = False
            parts = answer["parts"]
            if parts:
                with ThreadPoolExecutor(self.parallel) as pool:
                    for _ in pool.map(lambda p: self._put_part(f["path"], p), parts):
                        pass
                if progress:
                    progress(
                        f["path"], answer["uploaded"] + len(parts), answer["total"]
                    )
                continue
            if answer["uploaded"] < answer["total"]:
                # parts that never arrived: request them again
                stuck += 1
                if stuck > self.retries:
                    raise UploadError(
                        f"upload {upload_id}: {answer['total'] - answer['uploaded']} parts do not arrive"
                    )
                reissue = True
                continue
            response = self._call(
                "POST", f"/uploads/{upload_id}/complete", body, auth=True
            )
            if response.status_code == 409:
                logger.warning("Parts missing at completion: %s", response.text[:200])
                reissue = True
                continue
            self._json(response)
            return

    def _put_part(self, path: str, part: dict):
        start, end = part["start"], part["end"]
        for attempt in range(self.retries + 1):
            try:
                with open(path, "rb") as fh:
                    fh.seek(start)
                    data = fh.read(end - start)
                response = self.session.put(
                    part["url"], data=data, timeout=(30, 20 * 60)
                )
                if response.status_code < 300:
                    return
                if response.status_code == 403:
                    # an expired part URL: the part is requested again
                    logger.warning(
                        "Part %s refused (%s)", part["n"], response.text[:200]
                    )
                    return
                raise UploadError(f"part {part['n']}: HTTP {response.status_code}")
            except (requests.RequestException, UploadError):
                if attempt == self.retries:
                    raise
                logger.warning(
                    "Part %s failed, retrying in %ss",
                    part["n"],
                    self.retry_delay,
                    exc_info=True,
                )
                time.sleep(self.retry_delay)

    # --- the state file -------------------------------------------------------------------------------

    @staticmethod
    def _files(file_paths: List[str]) -> List[dict]:
        return [
            {"path": os.path.abspath(p), "size": os.path.getsize(p)} for p in file_paths
        ]

    def has_state(self, sporting_event_id: str, file_paths: List[str]) -> bool:
        """Is there an earlier upload of these files to continue (or to return)?"""
        return self._load_state(sporting_event_id, self._files(file_paths)) is not None

    def _load_state(self, sporting_event_id: str, files: List[dict]) -> Optional[dict]:
        if not self.state_file or not os.path.exists(self.state_file):
            return None
        with open(self.state_file) as fh:
            state = json.load(fh)
        same = state.get("sportingEventId") == sporting_event_id and [
            (f["path"], f["size"]) for f in state.get("files", [])
        ] == [(f["path"], f["size"]) for f in files]
        if not same:
            logger.warning(
                "State file %s is for another upload; starting a new one",
                self.state_file,
            )
            return None
        return state

    def _save_state(self, state: dict):
        if not self.state_file:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.state_file)), exist_ok=True)
        tmp = self.state_file + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(state, fh)
        os.replace(tmp, self.state_file)
