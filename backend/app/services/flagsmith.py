import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple
import httpx
from app.config import settings

STANDARD_ENVIRONMENTS: List[Tuple[str, str, str]] = [
    ("development", "Development", "Local / feature branch development environment"),
    ("staging", "Staging", "Pre-production testing and integration verification"),
    ("production", "Production", "Live production environment serving real end users"),
]


class FlagsmithAdapterError(Exception):
    """Raised when a Flagsmith API request fails unexpectedly."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


class FlagsmithService:
    """
    Reusable adapter for interacting with a genuine self-hosted Flagsmith instance.

    Consulted OpenAPI v1 paths & security schemes:
    1. Instance health:
       - GET {origin}/health
    2. Public SDK / Flags API (uses client-side or server-side environment key):
       - GET {api_base}/flags/ with header 'X-Environment-Key: <env_key>'
    3. Management API (strictly server-side via FLAGSMITH_API_TOKEN):
       - GET {api_base}/organisations/
       - GET {api_base}/projects/
       - GET {api_base}/environments/?project={project_id}
       - GET {api_base}/environments/{api_key}/
       - GET {api_base}/projects/{project_pk}/features/
       - GET {api_base}/environments/{environment_api_key}/featurestates/
       Auth header: 'Authorization: Api-Key <token>' (or 'Token <token>')
    """

    def __init__(
        self,
        api_base: Optional[str] = None,
        origin: Optional[str] = None,
        dev_key: Optional[str] = None,
        staging_key: Optional[str] = None,
        prod_key: Optional[str] = None,
        api_token: Optional[str] = None,
        auth_scheme: Optional[str] = None,
        project_id: Optional[int] = None,
        timeout: Optional[float] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.api_base = (api_base if api_base is not None else settings.flagsmith_api_base).rstrip("/")
        self.origin = (origin if origin is not None else settings.flagsmith_origin).rstrip("/")
        self.dev_key = dev_key if dev_key is not None else (settings.FLAGSMITH_DEV_KEY or "")
        self.staging_key = staging_key if staging_key is not None else (settings.FLAGSMITH_STAGING_KEY or "")
        self.prod_key = prod_key if prod_key is not None else (settings.FLAGSMITH_PROD_KEY or "")
        self.api_token = api_token if api_token is not None else settings.management_api_token
        self.auth_scheme = (auth_scheme if auth_scheme is not None else settings.FLAGSMITH_API_AUTH_SCHEME).strip()
        self.project_id = project_id if project_id is not None else settings.FLAGSMITH_PROJECT_ID
        self.timeout = timeout if timeout is not None else settings.FLAGSMITH_TIMEOUT_SECONDS
        self.transport = transport

    def _client(self) -> httpx.AsyncClient:
        kwargs: Dict[str, Any] = {"timeout": self.timeout}
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.AsyncClient(**kwargs)

    @asynccontextmanager
    async def _use_client(
        self, client: Optional[httpx.AsyncClient] = None
    ) -> AsyncIterator[httpx.AsyncClient]:
        if client is not None:
            yield client
        else:
            async with self._client() as owned_client:
                yield owned_client

    def _env_key_map(self) -> Dict[str, str]:
        return {
            "development": (self.dev_key or "").strip(),
            "staging": (self.staging_key or "").strip(),
            "production": (self.prod_key or "").strip(),
        }

    def get_configured_environments(self) -> Dict[str, bool]:
        """Returns whether an environment key is configured per standard environment."""
        return {env_id: bool(key) for env_id, key in self._env_key_map().items()}

    def is_management_token_configured(self) -> bool:
        return bool((self.api_token or "").strip())

    def _management_headers(self) -> Dict[str, str]:
        token = (self.api_token or "").strip()
        return {
            "Authorization": f"{self.auth_scheme} {token}",
            "Accept": "application/json",
        }

    def _sanitize_error(self, text: Any) -> str:
        msg = str(text or "")
        for secret in (self.dev_key, self.staging_key, self.prod_key, self.api_token):
            clean = (secret or "").strip()
            if clean:
                msg = msg.replace(clean, "[REDACTED_KEY]")
        return msg

    @staticmethod
    def _normalize_value(raw_val: Any) -> Optional[str]:
        if raw_val is None:
            return None
        if isinstance(raw_val, bool):
            return "true" if raw_val else "false"
        return str(raw_val)

    @staticmethod
    def _extract_paginated_results(payload: Any) -> List[Dict[str, Any]]:
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict) and isinstance(payload.get("results"), list):
            return payload["results"]
        return []

    async def check_instance_health(
        self, client: Optional[httpx.AsyncClient] = None
    ) -> Dict[str, Any]:
        """
        Probes Flagsmith's root /health endpoint (documented for self-hosted deployments).
        """
        health_url = f"{self.origin}/health"
        checked_at = datetime.now(timezone.utc)
        try:
            async with self._use_client(client) as http:
                response = await http.get(health_url, timeout=min(self.timeout, 3.0))
                reachable = 200 <= response.status_code < 400
                return {
                    "reachable": reachable,
                    "url": health_url,
                    "status_code": response.status_code,
                    "error": None if reachable else f"Unexpected HTTP {response.status_code}",
                    "checked_at": checked_at,
                }
        except Exception as exc:
            return {
                "reachable": False,
                "url": health_url,
                "status_code": None,
                "error": f"Unable to reach Flagsmith at {health_url}: {self._sanitize_error(exc)}",
                "checked_at": checked_at,
            }

    async def fetch_environment_flags(
        self, env_key: str, client: Optional[httpx.AsyncClient] = None
    ) -> List[Dict[str, Any]]:
        """
        Calls official Flags SDK API:
        GET {api_base}/flags/ with header X-Environment-Key.
        Returns normalized list of evaluated flags without exposing credentials.
        """
        clean_key = (env_key or "").strip()
        if not clean_key:
            return []

        url = f"{self.api_base}/flags/"
        headers = {
            "X-Environment-Key": clean_key,
            "Accept": "application/json",
        }
        async with self._use_client(client) as http:
            response = await http.get(url, headers=headers)
            response.raise_for_status()
            payload = response.json()

        raw_flags = payload if isinstance(payload, list) else []
        normalized: List[Dict[str, Any]] = []
        for item in raw_flags:
            feature = item.get("feature") or {}
            name = feature.get("name")
            if not name:
                continue
            normalized.append(
                {
                    "feature_id": feature.get("id"),
                    "name": name,
                    "type": feature.get("type") or "STANDARD",
                    "description": feature.get("description"),
                    "enabled": bool(item.get("enabled", False)),
                    "value": self._normalize_value(item.get("feature_state_value")),
                    "variant": item.get("variant"),
                    "reason": item.get("reason"),
                }
            )
        return normalized

    async def fetch_projects(
        self, client: Optional[httpx.AsyncClient] = None
    ) -> List[Dict[str, Any]]:
        """Calls Management API: GET {api_base}/projects/."""
        if not self.is_management_token_configured():
            return []
        url = f"{self.api_base}/projects/"
        async with self._use_client(client) as http:
            response = await http.get(url, headers=self._management_headers())
            response.raise_for_status()
            return self._extract_paginated_results(response.json())

    async def fetch_project_environments(
        self, project_id: int, client: Optional[httpx.AsyncClient] = None
    ) -> List[Dict[str, Any]]:
        """Calls Management API: GET {api_base}/environments/?project={project_id}."""
        if not self.is_management_token_configured():
            return []
        url = f"{self.api_base}/environments/"
        async with self._use_client(client) as http:
            response = await http.get(
                url,
                params={"project": project_id},
                headers=self._management_headers(),
            )
            response.raise_for_status()
            return self._extract_paginated_results(response.json())

    async def fetch_environment_metadata(
        self, env_key: str, client: Optional[httpx.AsyncClient] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Calls Management API: GET {api_base}/environments/{api_key}/
        Strips the raw api_key before returning metadata so secrets are never leaked.
        """
        if not self.is_management_token_configured() or not (env_key or "").strip():
            return None
        url = f"{self.api_base}/environments/{env_key.strip()}/"
        async with self._use_client(client) as http:
            response = await http.get(url, headers=self._management_headers())
            response.raise_for_status()
            data = response.json()
        return {
            "flagsmith_env_id": data.get("id"),
            "name": data.get("name"),
            "project": data.get("project"),
            "use_v2_feature_versioning": data.get("use_v2_feature_versioning"),
            "hide_sensitive_data": data.get("hide_sensitive_data"),
            "minimum_change_request_approvals": data.get("minimum_change_request_approvals"),
        }

    async def fetch_project_features(
        self, project_id: int, client: Optional[httpx.AsyncClient] = None
    ) -> List[Dict[str, Any]]:
        """
        Calls Management API: GET {api_base}/projects/{project_pk}/features/
        Fetches paginated project-level feature catalog.
        """
        if not self.is_management_token_configured():
            return []
        features: List[Dict[str, Any]] = []
        next_url: Optional[str] = f"{self.api_base}/projects/{project_id}/features/"
        params: Optional[Dict[str, Any]] = {"page_size": 100}

        async with self._use_client(client) as http:
            while next_url:
                response = await http.get(next_url, params=params, headers=self._management_headers())
                response.raise_for_status()
                payload = response.json()
                features.extend(self._extract_paginated_results(payload))
                next_url = payload.get("next") if isinstance(payload, dict) else None
                params = None  # 'next' URL already contains pagination query parameters
        return features

    async def fetch_environment_feature_states(self, env_key: str) -> List[Dict[str, Any]]:
        """
        Calls Management API: GET {api_base}/environments/{environment_api_key}/featurestates/
        Useful for inspecting environment-level states when Management token is present.
        """
        if not self.is_management_token_configured() or not (env_key or "").strip():
            return []
        url = f"{self.api_base}/environments/{env_key.strip()}/featurestates/"
        async with self._client() as client:
            response = await client.get(url, headers=self._management_headers())
            response.raise_for_status()
            return self._extract_paginated_results(response.json())

    async def resolve_environment_key(self, env_id: str) -> str:
        """
        Resolves a validated logical environment name ('development', 'staging', 'production')
        to its server-side environment API key. Never accepts arbitrary client environment IDs.
        """
        key_map = self._env_key_map()
        if env_id not in key_map:
            raise FlagsmithAdapterError(
                f"Invalid environment '{env_id}'. Must be one of: development, staging, production.",
                status_code=400,
            )

        explicit_key = key_map[env_id]
        if explicit_key:
            return explicit_key

        if self.is_management_token_configured():
            projects = await self.fetch_projects()
            selected_project = None
            if self.project_id is not None:
                selected_project = next((p for p in projects if p.get("id") == self.project_id), None)
            elif projects:
                selected_project = projects[0]

            if selected_project:
                envs = await self.fetch_project_environments(selected_project["id"])
                match = next(
                    (e for e in envs if (e.get("name") or "").strip().lower() == env_id),
                    None,
                )
                if match and match.get("api_key"):
                    return match["api_key"]

        raise FlagsmithAdapterError(
            f"No Flagsmith environment key configured for '{env_id}' in backend/.env.",
            status_code=400,
        )

    async def fetch_single_environment_flag(self, env_id: str, flag_name: str) -> Dict[str, Any]:
        """
        Reads the current evaluated state of a single flag from Flagsmith's
        GET {api_base}/flags/ endpoint using server-side environment credentials.
        """
        env_key = await self.resolve_environment_key(env_id)
        try:
            flags = await self.fetch_environment_flags(env_key)
        except httpx.HTTPStatusError as exc:
            raise FlagsmithAdapterError(
                f"Flagsmith read failed with HTTP {exc.response.status_code}",
                status_code=502,
            ) from exc
        except Exception as exc:
            raise FlagsmithAdapterError(
                f"Failed to read Flagsmith environment '{env_id}': {self._sanitize_error(exc)}",
                status_code=502,
            ) from exc

        fetched_at = datetime.now(timezone.utc)
        match = next((f for f in flags if f.get("name") == flag_name), None)
        if not match:
            return {
                "present": False,
                "enabled": None,
                "value": None,
                "feature_id": None,
                "fetched_at": fetched_at,
            }
        return {
            "present": True,
            "enabled": bool(match.get("enabled", False)),
            "value": match.get("value"),
            "feature_id": match.get("feature_id"),
            "fetched_at": fetched_at,
        }

    @staticmethod
    def _build_feature_state_value(value: Optional[str]) -> Dict[str, Any]:
        normalized = value if value not in ("", None) else None
        return {
            "type": "unicode",
            "string_value": normalized,
            "integer_value": None,
            "boolean_value": None,
        }

    async def update_and_verify_flag_state(
        self,
        env_id: str,
        flag_name: str,
        enabled: bool,
        value: Optional[str],
    ) -> Dict[str, Any]:
        """
        Executes a flag update through Flagsmith's documented Management API
        (handling both v1 featurestates and v2 feature versioning) and then
        re-reads the flag via GET /api/v1/flags/ to verify the update succeeded.
        """
        if not self.is_management_token_configured():
            raise FlagsmithAdapterError(
                "Server-side FLAGSMITH_API_TOKEN is required in backend/.env to execute flag updates.",
                status_code=400,
            )

        env_key = await self.resolve_environment_key(env_id)
        headers = self._management_headers()
        normalized_target_val = self._normalize_value(value if value not in ("", None) else None)
        fs_value_payload = self._build_feature_state_value(normalized_target_val)

        try:
            async with self._client() as client:
                # 1. Verify environment belongs to authorized project & detect versioning mode
                env_resp = await client.get(f"{self.api_base}/environments/{env_key}/", headers=headers)
                env_resp.raise_for_status()
                env_data = env_resp.json()

                proj_id = env_data.get("project")
                if self.project_id is not None and proj_id != self.project_id:
                    raise FlagsmithAdapterError(
                        f"Environment '{env_id}' does not belong to configured project ID {self.project_id}.",
                        status_code=403,
                    )

                # 2. Resolve feature ID inside the authorized project
                feat_resp = await client.get(
                    f"{self.api_base}/projects/{proj_id}/features/",
                    params={"search": flag_name, "page_size": 100},
                    headers=headers,
                )
                feat_resp.raise_for_status()
                features = self._extract_paginated_results(feat_resp.json())
                feature = next((f for f in features if f.get("name") == flag_name), None)
                if not feature:
                    raise FlagsmithAdapterError(
                        f"Feature '{flag_name}' was not found in Flagsmith project {proj_id}.",
                        status_code=404,
                    )
                feature_id = feature["id"]

                # 3. Execute update using Flagsmith v2 versioning or v1 featurestates API
                if env_data.get("use_v2_feature_versioning"):
                    draft_resp = await client.post(
                        f"{self.api_base}/environments/{env_data['id']}/features/{feature_id}/versions/",
                        json={},
                        headers=headers,
                    )
                    draft_resp.raise_for_status()
                    version_uuid = draft_resp.json()["uuid"]

                    ver_fs_resp = await client.get(
                        f"{self.api_base}/environments/{env_data['id']}/features/{feature_id}/versions/{version_uuid}/featurestates/",
                        headers=headers,
                    )
                    ver_fs_resp.raise_for_status()
                    fs_list = self._extract_paginated_results(ver_fs_resp.json())
                    base_fs = next((fs for fs in fs_list if fs.get("feature_segment") is None), None)
                    if not base_fs:
                        raise FlagsmithAdapterError(
                            f"No base feature state found in draft version for '{flag_name}'.",
                            status_code=502,
                        )

                    patch_resp = await client.patch(
                        f"{self.api_base}/environments/{env_data['id']}/features/{feature_id}/versions/{version_uuid}/featurestates/{base_fs['id']}/",
                        json={"enabled": bool(enabled), "feature_state_value": fs_value_payload},
                        headers=headers,
                    )
                    patch_resp.raise_for_status()

                    pub_resp = await client.post(
                        f"{self.api_base}/environments/{env_data['id']}/features/{feature_id}/versions/{version_uuid}/publish/",
                        json={},
                        headers=headers,
                    )
                    pub_resp.raise_for_status()
                else:
                    fs_resp = await client.get(
                        f"{self.api_base}/environments/{env_key}/featurestates/",
                        params={"feature": feature_id},
                        headers=headers,
                    )
                    fs_resp.raise_for_status()
                    fs_list = self._extract_paginated_results(fs_resp.json())
                    base_fs = next(
                        (
                            fs
                            for fs in fs_list
                            if fs.get("identity") is None
                            and fs.get("feature_segment") is None
                            and (fs.get("feature") is None or fs.get("feature") == feature_id)
                        ),
                        None,
                    )
                    if not base_fs:
                        raise FlagsmithAdapterError(
                            f"No environment feature state found for '{flag_name}' in '{env_id}'.",
                            status_code=404,
                        )

                    patch_resp = await client.patch(
                        f"{self.api_base}/features/featurestates/{base_fs['id']}/",
                        json={
                            "environment": env_data["id"],
                            "feature": feature_id,
                            "enabled": bool(enabled),
                            "feature_state_value": fs_value_payload,
                        },
                        headers=headers,
                    )
                    patch_resp.raise_for_status()
        except FlagsmithAdapterError:
            raise
        except httpx.HTTPStatusError as exc:
            raise FlagsmithAdapterError(
                self._sanitize_error(
                    f"Flagsmith update failed (HTTP {exc.response.status_code}): {exc.response.text[:200]}"
                ),
                status_code=502,
            ) from exc
        except Exception as exc:
            raise FlagsmithAdapterError(
                f"Flagsmith update request failed: {self._sanitize_error(exc)}",
                status_code=502,
            ) from exc

        # 4. Mandatory verification read from Flagsmith before claiming success
        verified = await self.fetch_single_environment_flag(env_id, flag_name)
        verified_val = self._normalize_value(verified.get("value") if verified.get("value") not in ("", None) else None)
        if not verified.get("present"):
            raise FlagsmithAdapterError(
                f"Verification failed: '{flag_name}' was not returned by Flagsmith after update.",
                status_code=502,
            )
        if bool(verified.get("enabled")) != bool(enabled) or verified_val != normalized_target_val:
            raise FlagsmithAdapterError(
                f"Verification mismatch for '{flag_name}' in '{env_id}': "
                f"expected (enabled={enabled}, value={normalized_target_val!r}), "
                f"Flagsmith returned (enabled={verified.get('enabled')}, value={verified_val!r}).",
                status_code=502,
            )

        return {
            "verified": True,
            "enabled": verified["enabled"],
            "value": verified_val,
            "verified_at": verified["fetched_at"],
        }

    async def gather_normalized_snapshot(self) -> Dict[str, Any]:
        """
        Gathers real environment metadata and flags across Development, Staging,
        and Production concurrently using one shared HTTPX client session, recording
        exact fetch timestamps and returning normalized, secret-free data.
        """
        snapshot_started_at = datetime.now(timezone.utc)
        key_map = self._env_key_map()
        configured_map = self.get_configured_environments()
        mgmt_enabled = self.is_management_token_configured()

        project_info: Optional[Dict[str, Any]] = None
        feature_catalog_by_name: Dict[str, Dict[str, Any]] = {}
        mgmt_envs_by_lower_name: Dict[str, Dict[str, Any]] = {}
        mgmt_error: Optional[str] = None

        async with self._client() as shared_client:
            async def _gather_mgmt() -> None:
                nonlocal project_info, mgmt_error
                if not mgmt_enabled:
                    return
                try:
                    projects = await self.fetch_projects(client=shared_client)
                    selected_project = None
                    if self.project_id is not None:
                        selected_project = next(
                            (p for p in projects if p.get("id") == self.project_id), None
                        )
                    elif projects:
                        selected_project = projects[0]

                    if selected_project:
                        project_info = {
                            "id": selected_project.get("id"),
                            "name": selected_project.get("name"),
                            "organisation": selected_project.get("organisation"),
                            "minimum_change_request_approvals": selected_project.get(
                                "minimum_change_request_approvals"
                            ),
                        }
                        proj_id = selected_project["id"]
                        proj_envs, proj_features = await asyncio.gather(
                            self.fetch_project_environments(proj_id, client=shared_client),
                            self.fetch_project_features(proj_id, client=shared_client),
                        )
                        for env_obj in proj_envs:
                            env_name_lower = (env_obj.get("name") or "").strip().lower()
                            if env_name_lower:
                                mgmt_envs_by_lower_name[env_name_lower] = env_obj

                        for feat in proj_features:
                            fname = feat.get("name")
                            if fname:
                                feature_catalog_by_name[fname] = {
                                    "id": feat.get("id"),
                                    "name": fname,
                                    "type": feat.get("type") or "STANDARD",
                                    "description": feat.get("description"),
                                    "is_archived": feat.get("is_archived", False),
                                    "is_server_key_only": feat.get("is_server_key_only", False),
                                }
                except httpx.HTTPStatusError as exc:
                    mgmt_error = f"Management API HTTP {exc.response.status_code}"
                except Exception as exc:
                    mgmt_error = f"Management API connection failed: {self._sanitize_error(exc)}"

            async def _fetch_explicit_env(
                env_id: str, key: str
            ) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str], datetime]:
                try:
                    flags = await self.fetch_environment_flags(key, client=shared_client)
                    return flags, None, datetime.now(timezone.utc)
                except httpx.HTTPStatusError as exc:
                    return (
                        None,
                        self._sanitize_error(
                            f"Flagsmith HTTP {exc.response.status_code}: {exc.response.text[:200]}"
                        ),
                        datetime.now(timezone.utc),
                    )
                except Exception as exc:
                    return (
                        None,
                        f"Failed to reach Flagsmith: {self._sanitize_error(exc)}",
                        datetime.now(timezone.utc),
                    )

            explicit_envs = [
                (env_id, key_map[env_id])
                for env_id, _, _ in STANDARD_ENVIRONMENTS
                if key_map[env_id]
            ]
            health, _ = await asyncio.gather(
                self.check_instance_health(client=shared_client),
                _gather_mgmt(),
            )
            explicit_results_list = (
                await asyncio.gather(*[_fetch_explicit_env(env_id, k) for env_id, k in explicit_envs])
                if explicit_envs
                else []
            )
            explicit_results = {
                env_id: res for (env_id, _), res in zip(explicit_envs, explicit_results_list)
            }

            env_results: Dict[str, Dict[str, Any]] = {}
            normalized_environments: List[Dict[str, Any]] = []

            for env_id, display_name, default_desc in STANDARD_ENVIRONMENTS:
                explicit_key = key_map[env_id]
                mgmt_env = mgmt_envs_by_lower_name.get(env_id)

                effective_key = explicit_key or (mgmt_env.get("api_key", "") if mgmt_env else "")
                is_configured = bool(effective_key)
                flags: List[Dict[str, Any]] = []
                reachable = False
                error_msg: Optional[str] = None
                source = "not_configured"
                meta: Optional[Dict[str, Any]] = None
                fetched_at = datetime.now(timezone.utc)

                if mgmt_env:
                    meta = {
                        "flagsmith_env_id": mgmt_env.get("id"),
                        "name": mgmt_env.get("name"),
                        "use_v2_feature_versioning": mgmt_env.get("use_v2_feature_versioning"),
                        "hide_sensitive_data": mgmt_env.get("hide_sensitive_data"),
                        "minimum_change_request_approvals": mgmt_env.get(
                            "minimum_change_request_approvals"
                        ),
                    }

                if env_id in explicit_results:
                    fetched_flags, err, ts = explicit_results[env_id]
                    fetched_at = ts
                    if fetched_flags is not None:
                        flags = fetched_flags
                        reachable = True
                        source = "flags_api"
                        if mgmt_enabled and meta is None and explicit_key:
                            try:
                                meta = await self.fetch_environment_metadata(
                                    explicit_key, client=shared_client
                                )
                            except Exception:
                                pass
                    else:
                        error_msg = err
                elif is_configured:
                    try:
                        flags = await self.fetch_environment_flags(
                            effective_key, client=shared_client
                        )
                        fetched_at = datetime.now(timezone.utc)
                        reachable = True
                        source = "flags_api"
                    except httpx.HTTPStatusError as exc:
                        fetched_at = datetime.now(timezone.utc)
                        error_msg = self._sanitize_error(
                            f"Flagsmith HTTP {exc.response.status_code}: {exc.response.text[:200]}"
                        )
                    except Exception as exc:
                        fetched_at = datetime.now(timezone.utc)
                        error_msg = f"Failed to reach Flagsmith: {self._sanitize_error(exc)}"
                elif mgmt_error:
                    error_msg = mgmt_error

                env_results[env_id] = {
                    "configured": is_configured,
                    "reachable": reachable,
                    "flags": flags,
                    "error": error_msg,
                    "source": source,
                    "fetched_at": fetched_at,
                }

                normalized_environments.append(
                    {
                        "id": env_id,
                        "name": (meta or {}).get("name") or display_name,
                        "configured": is_configured,
                        "reachable": reachable,
                        "flag_count": len(flags),
                        "description": default_desc,
                        "source": source,
                        "fetched_at": fetched_at,
                        "flagsmith_env_id": (meta or {}).get("flagsmith_env_id"),
                        "use_v2_feature_versioning": (meta or {}).get("use_v2_feature_versioning"),
                        "hide_sensitive_data": (meta or {}).get("hide_sensitive_data"),
                        "minimum_change_request_approvals": (meta or {}).get(
                            "minimum_change_request_approvals"
                        ),
                        "error": error_msg,
                    }
                )

        return {
            "snapshot_at": snapshot_started_at,
            "flagsmith_health": health,
            "auth_mode": {
                "client_keys_configured": configured_map,
                "management_token_configured": mgmt_enabled,
                "management_error": mgmt_error,
            },
            "project": project_info,
            "feature_catalog_by_name": feature_catalog_by_name,
            "env_results": env_results,
            "environments": normalized_environments,
        }


flagsmith_service = FlagsmithService()
