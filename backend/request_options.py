"""The creation options: GET /users/{user}/capabilities and the server settings that decide which formats and languages are ready (docs/CREATE_OPTIONS_FLOW.md).

One small Lambda with no data access and no IAM beyond logging. The same settings are given to the launcher, which refuses a format that is not ready, and to every function in
`also` that reads them through engine/format_options (the Plan step: a recording-led plan picks its shape among the ready ones, R314).
Switch a format on with a stack context key, e.g. `-c readyAspects=16:9,9:16 -c betaAspects=9:16`; nothing else changes.
4K is switched on the same way: `-c readyResolutions=720p,1080p,2160p` (default `720p,1080p`, i.e. no 4K), see docs/FOUR_K.md.
"""
from typing import Callable, Dict, Sequence

from aws_cdk import Duration, aws_apigateway as apigw, aws_lambda as _lambda
from constructs import Construct
from api_integration import lambda_integration


def resolve_ready_languages(asked, video_languages: str) -> str:
    """R454: the READY_LANGUAGES of a stage. `asked` is `-c readyLanguages=...` (None or empty: every language the stage narrates); `video_languages` the stage's videoLanguages (empty: English and
    Spanish, the engine's own default). A language the stage does not narrate is refused at synth: the engine would ignore that choice without saying so."""
    narrated = [x.strip().lower() for x in (video_languages or "en,es").split(",") if x.strip()]
    ready = [x.strip().lower() for x in str(asked or "").split(",") if x.strip()] or list(narrated)
    extra = [x for x in ready if x not in narrated]
    if extra:
        raise ValueError(f"readyLanguages lists {', '.join(extra)}, which this stage does not narrate (videoLanguages: {', '.join(narrated)}). See docs/LANGUAGES.md.")
    return ",".join(ready)


class RequestOptions(Construct):
    def __init__(
        self, scope: Construct, construct_id: str, *, make_fn: Callable[..., _lambda.Function], user_id_resource: apigw.IResource, cognito_auth: Dict, launcher_fn: _lambda.Function,
        ready_aspects: str = "16:9", beta_aspects: str = "", ready_languages: str = "en,es", intake_enabled: bool = False, ready_resolutions: str = "720p,1080p",
        also: Sequence[_lambda.Function] = (),
    ) -> None:
        super().__init__(scope, construct_id)
        settings = {"READY_ASPECTS": ready_aspects, "BETA_ASPECTS": beta_aspects, "READY_LANGUAGES": ready_languages, "READY_RESOLUTIONS": ready_resolutions}
        self.fn = make_fn("CapabilitiesFunction", "capabilities_api", "capabilities_api.handler", timeout=Duration.seconds(5), env={**settings, "INTAKE_ENABLED": "1" if intake_enabled else "0"})
        self.settings = dict(settings)
        for fn in (launcher_fn, *also):   # ONE source: the launcher refuses what capabilities does not list as ready; the Plan step chooses among the same list
            for k, v in settings.items():
                fn.add_environment(k, v)
        res = user_id_resource.add_resource("capabilities")
        res.add_cors_preflight(allow_origins=apigw.Cors.ALL_ORIGINS, allow_methods=["GET", "OPTIONS"], allow_headers=["Content-Type", "Authorization", "X-Region", "X-Timezone", "X-Locale"])
        res.add_method("GET", lambda_integration(self.fn), **cognito_auth)
