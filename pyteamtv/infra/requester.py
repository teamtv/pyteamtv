import time
from copy import copy
from typing import Optional

import requests
import logging


logger = logging.getLogger(__name__)


class Requester(object):
    def __init__(
        self,
        base_url,
        jwt_token,
        headers: dict = None,
        use_cache: bool = False,
        timeout: Optional[int] = 30,
        tenant_id: Optional[str] = None,
    ):
        self._base_url = base_url
        # the tenant of the resource group this requester acts for (not sent with API requests)
        self.tenant_id = tenant_id
        self.jwt_token = jwt_token
        self.headers = dict(**headers) if headers else {}
        self.use_cache = use_cache
        self.timeout = timeout
        self._session = None

    @property
    def session(self):
        if not getattr(self, "_session", None):
            if self.use_cache:
                import requests_cache
                import hashlib
                from datetime import timedelta

                self._session = requests_cache.CachedSession(
                    hashlib.md5(self.jwt_token.encode("ascii")).hexdigest(),
                    expire_after=timedelta(days=1),
                )
            else:
                self._session = requests.Session()

        return self._session

    def __getstate__(self):
        d = copy(self.__dict__)
        if "_session" in d:
            del d["_session"]
        return d

    def request(self, method, url, input_=None):
        import pyteamtv

        start = time.time()
        headers = self.headers
        headers["Authorization"] = f"Bearer {self.jwt_token}"
        headers["User-Agent"] = f"pyteamtv {pyteamtv.__version__}"

        # Log headers with redacted authorization
        safe_headers = {
            k: ("REDACTED" if k.lower() == "authorization" else v)
            for k, v in headers.items()
        }
        logger.debug(f"Sending {method} request to {url} - {safe_headers}")

        response = self.session.request(
            method,
            self._base_url + url,
            headers=headers,
            json=input_,
            timeout=self.timeout,
        )
        took = time.time() - start
        logger.debug(f"Request took: {took * 1000:.2f}ms")

        try:
            response.raise_for_status()
        except requests.HTTPError as e:
            # Enhance the exception with request and response details
            error_msg = (
                f"HTTP {response.status_code} Error: {e}\n"
                f"Request: {method} {self._base_url + url}\n"
                f"Request Body: {input_}\n"
                f"Response Content: {response.text}"
            )
            raise requests.HTTPError(error_msg, response=response) from e

        return response.json()

    @property
    def base_url(self):
        return self._base_url

    def with_extra_headers(self, headers: dict, tenant_id: Optional[str] = None):
        new_headers = dict(**self.headers)
        new_headers.update(headers)
        return self.__class__(
            self._base_url,
            jwt_token=self.jwt_token,
            headers=new_headers,
            use_cache=self.use_cache,
            timeout=self.timeout,
            tenant_id=tenant_id or getattr(self, "tenant_id", None),
        )
