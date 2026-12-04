"""Share links for videos, in a stack of its own (R349 rebuild; the first design is docs/SHARE_PREVIEWS_2026-11-28.md, the privacy model is docs/SHARE_LINK_R349.md): the main stack is near its 500-resource limit.

    cdk deploy videomk-<stage>-share -c stage=<stage> -c share=1 -c sharePoolId=... -c shareClientIds=a,b -c shareVideosTable=<name>

What it holds:
  * a links table (one row per link: token, video, owner, created, revoked, optional expiry; revoked rows expire after 30 days);
  * a private bucket with only the two STILLS of a share (<token>/og.jpg preview card, <token>/poster.jpg), read through CloudFront (OAC), short cache (60 s);
  * the PUBLIC watch function behind an HTTP API (GET /{token}, /{token}/stream, /{token}/url): never cached by CloudFront, it renders the page while the link is live and answers 404 when it is not, and it
    signs one-minute stream addresses of the video in the main stack's assets bucket (the video is never copied and has no permanent address);
  * the owner's function behind a second HTTP API with the main API's Cognito sign-in (POST/GET/DELETE .../videos/{id}/share): create, see, turn off;
  * the report function (R269) when a feedback table is given.
The main stack learns nothing: no cross-stack reference. The functions read the main stack's videos table by NAME and sign for its bucket by NAME. With this stack absent the apps have no link to offer.

Address of a share: https://<share host>/<token>. The host is the distribution's own domain until a custom one is chosen (-c shareHost=share.videomk.com -c shareCertArn=<ACM certificate in us-east-1>).
"""
import os
import shutil
from typing import List, Optional

from aws_cdk import CfnOutput, Duration, Fn, RemovalPolicy, Stack, aws_cloudfront as cf, aws_cloudfront_origins as origins, aws_dynamodb as dynamodb, aws_iam as iam, aws_lambda as _lambda, aws_logs as logs, aws_s3 as s3
from aws_cdk import aws_apigatewayv2 as apigw2, aws_apigatewayv2_authorizers as authorizers, aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_certificatemanager as acm
from constructs import Construct

HERE = os.path.dirname(os.path.abspath(__file__))

# CloudFront Function (viewer request, JS 2.0): hand the viewer's host to the watch function as X-Share-Host, replacing anything the viewer sent
HOST_FUNCTION = "function handler(e){var r=e.request;r.headers['x-share-host']={value:(r.headers.host&&r.headers.host.value)||e.context.distributionDomainName};return r;}"

def bundle(out_dir: Optional[str] = None) -> str:
    """The function's code folder: the handler and the page maker, flat."""
    out = out_dir or os.path.join(HERE, "build", "share_fn")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    for name in ("share_api.py", "share_page.py", "share_report.py", "share_links.py", "share_watch.py"):
        shutil.copyfile(os.path.join(HERE, "lambdas", "share", name), os.path.join(out, name))
    return out


class ShareStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, stage: str, videos_table_name: str, assets_bucket: str, user_pool_id: str, client_ids: List[str], share_host: Optional[str] = None,
                 cert_arn: Optional[str] = None, bundle_dir: Optional[str] = None, feedback_table_name: Optional[str] = None, **kw) -> None:
        super().__init__(scope, cid, **kw)
        keep = RemovalPolicy.RETAIN if stage == "prod" else RemovalPolicy.DESTROY
        bucket = s3.Bucket(self, "ShareBucket", block_public_access=s3.BlockPublicAccess.BLOCK_ALL, encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True,
                           removal_policy=keep, auto_delete_objects=keep == RemovalPolicy.DESTROY)
        cert = acm.Certificate.from_certificate_arn(self, "Cert", cert_arn) if share_host and cert_arn else None
        name = f"videomk-{stage}-share"

        # ---- the links table: the single place that says "this link works"
        links = dynamodb.Table(self, "LinksTable", partition_key=dynamodb.Attribute(name="token", type=dynamodb.AttributeType.STRING), billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
                               time_to_live_attribute="ttl", point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(point_in_time_recovery_enabled=stage == "prod"), removal_policy=keep)
        env = {"VIDEOS_TABLE": videos_table_name, "ASSETS_BUCKET": assets_bucket, "SHARE_BUCKET": bucket.bucket_name, "LINKS_TABLE": links.table_name}
        table_arn = f"arn:aws:dynamodb:{self.region}:{self.account}:table/{videos_table_name}"

        # ---- the PUBLIC watch function (no sign-in): page, stream redirect, JSON. Read only: it never writes anywhere.
        wlog = logs.LogGroup(self, "WatchLogs", log_group_name=f"/aws/lambda/{name}-watch", retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY)
        watch_fn = _lambda.Function(
            self, "WatchFn", function_name=f"{name}-watch", runtime=_lambda.Runtime.PYTHON_3_12, architecture=_lambda.Architecture.X86_64, handler="share_watch.handler",
            code=_lambda.Code.from_asset(bundle(bundle_dir)), timeout=Duration.seconds(10), memory_size=256, log_group=wlog, reserved_concurrent_executions=50,   # a flood cannot use the account's concurrency
            environment={**env, "SHARE_HOST": share_host if cert else ""}, description="Public watch page and short-lived stream addresses of a shared video (R349)")
        watch_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem"], resources=[table_arn, links.table_arn]))   # the video row and the link record: reads only
        watch_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"arn:aws:s3:::{assets_bucket}/videos/*"]))   # needed to SIGN the minute-long address; no other bucket, no listing
        watch_api = apigw2.HttpApi(self, "WatchApi", api_name=f"{name}-watch", create_default_stage=True)
        watch_int = integrations.HttpLambdaIntegration("WatchInt", watch_fn)
        for suffix in ("", "/stream", "/url"):
            watch_api.add_routes(path="/{token}" + suffix, methods=[apigw2.HttpMethod.GET, apigw2.HttpMethod.HEAD], integration=watch_int)
        watch_stage = watch_api.default_stage.node.default_child   # the platform's own ceiling in front of the function: 100 requests a second, bursts of 200 (token guessing is hopeless at 128 bits; this stops floods)
        watch_stage.default_route_settings = apigw2.CfnStage.RouteSettingsProperty(throttling_rate_limit=100, throttling_burst_limit=200)
        watch_origin = origins.HttpOrigin(Fn.select(2, Fn.split("/", watch_api.api_endpoint)), protocol_policy=cf.OriginProtocolPolicy.HTTPS_ONLY)

        # The video plays from the assets bucket's signed address (a redirect from /{token}/stream), so the page's policy allows that one host for media and nothing else.
        media_host = f"https://{assets_bucket}.s3.{self.region}.amazonaws.com"
        import importlib.util
        spec = importlib.util.spec_from_file_location("share_page_for_csp", os.path.join(HERE, "lambdas", "share", "share_page.py"))
        page_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(page_mod)   # the page's one script is allowed by its HASH, nothing else may run
        headers = cf.ResponseHeadersPolicy(self, "ShareHeaders", security_headers_behavior=cf.ResponseSecurityHeadersBehavior(
            content_type_options=cf.ResponseHeadersContentTypeOptions(override=True),
            referrer_policy=cf.ResponseHeadersReferrerPolicy(referrer_policy=cf.HeadersReferrerPolicy.NO_REFERRER, override=True),
            strict_transport_security=cf.ResponseHeadersStrictTransportSecurity(access_control_max_age=Duration.days(365), include_subdomains=True, override=True),
            content_security_policy=cf.ResponseHeadersContentSecurityPolicy(override=True, content_security_policy=(
                f"default-src 'none'; img-src 'self'; media-src 'self' {media_host}; script-src '{page_mod.PLAYER_JS_HASH}'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"))),
            custom_headers_behavior=cf.ResponseCustomHeadersBehavior(custom_headers=[cf.ResponseCustomHeader(header="X-Robots-Tag", value="noindex, nofollow, noarchive", override=True)]))
        watch_origin_policy = cf.OriginRequestPolicy(self, "WatchOriginPolicy", header_behavior=cf.OriginRequestHeaderBehavior.allow_list("Accept-Language", "Sec-Fetch-Dest", "X-Share-Host"),
                                                     query_string_behavior=cf.OriginRequestQueryStringBehavior.none(), cookie_behavior=cf.OriginRequestCookieBehavior.none())
        s3_origin = origins.S3BucketOrigin.with_origin_access_control(bucket)
        still_cache = cf.CachePolicy(self, "StillCache", default_ttl=Duration.seconds(60), min_ttl=Duration.seconds(0), max_ttl=Duration.seconds(60))   # the stills: a turned-off link's still is deleted and invalidated, and this is the worst case
        # the address the viewer used (the custom host or the distribution's own) goes to the function as X-Share-Host, set here (a viewer-sent value is overwritten): the function cannot be given the
        # distribution's address as an environment value without a dependency cycle (the distribution's origin is the function's API)
        host_fn = cf.Function(self, "ShareHostFunction", runtime=cf.FunctionRuntime.JS_2_0, code=cf.FunctionCode.from_inline(HOST_FUNCTION))
        dist = cf.Distribution(
            self, "ShareDistribution", comment=f"VideoMK {stage} share links", price_class=cf.PriceClass.PRICE_CLASS_100, http_version=cf.HttpVersion.HTTP2_AND_3,
            default_behavior=cf.BehaviorOptions(origin=watch_origin, viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS, allowed_methods=cf.AllowedMethods.ALLOW_GET_HEAD,
                                                cache_policy=cf.CachePolicy.CACHING_DISABLED, origin_request_policy=watch_origin_policy, response_headers_policy=headers,
                                                function_associations=[cf.FunctionAssociation(function=host_fn, event_type=cf.FunctionEventType.VIEWER_REQUEST)]),   # pages and stream addresses are NEVER cached
            domain_names=[share_host] if cert else None, certificate=cert)
        for pattern in ("*/og.jpg", "*/poster.jpg"):
            dist.add_behavior(pattern, s3_origin, viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS, allowed_methods=cf.AllowedMethods.ALLOW_GET_HEAD, cache_policy=still_cache,
                              response_headers_policy=headers)
        host = share_host if cert else dist.distribution_domain_name

        log_group = logs.LogGroup(self, "ShareLogs", log_group_name=f"/aws/lambda/{name}", retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY)
        func = _lambda.Function(
            self, "ShareFn", function_name=name, runtime=_lambda.Runtime.PYTHON_3_12, architecture=_lambda.Architecture.X86_64, handler="share_api.handler",
            code=_lambda.Code.from_asset(bundle(bundle_dir)), timeout=Duration.seconds(60), memory_size=512, log_group=log_group,
            environment={**env, "SHARE_HOST": host, "DISTRIBUTION_ID": dist.distribution_id},
            description="The owner's side of a share link: create, see, turn off (R349, docs/SHARE_LINK_R349.md)")
        func.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:UpdateItem"], resources=[table_arn]))
        func.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], resources=[links.table_arn]))
        func.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"arn:aws:s3:::{assets_bucket}/videos/*"]))   # copy source: the two covers only (the video is never copied)
        func.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject", "s3:DeleteObject"], resources=[bucket.arn_for_objects("*")]))   # the two stills of a link in, and out again (explicit: no s3:Abort*/Legal-hold wildcards of the CDK helpers)
        func.add_to_role_policy(iam.PolicyStatement(actions=["cloudfront:CreateInvalidation"], resources=[f"arn:aws:cloudfront::{self.account}:distribution/{dist.distribution_id}"]))

        # ---- R269: "Report this video" on the public page (docs/AI_CONSENT_AND_REPORT_2026-11-30.md). Needs the feedback table's NAME (-c shareFeedbackTable=<main stack output FeedbackTableName>); without it
        # the pages carry no report link (REPORT_ENABLED is set on the share function only here), so no link ever leads nowhere.
        report_api = None
        if feedback_table_name:
            limits = dynamodb.Table(self, "ReportLimits", partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING), billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
                                    time_to_live_attribute="ttl", removal_policy=RemovalPolicy.DESTROY)   # counters and the day's salt only; everything expires within about a day
            rlog = logs.LogGroup(self, "ReportLogs", log_group_name=f"/aws/lambda/{name}-report", retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY)
            report_fn = _lambda.Function(
                self, "ReportFn", function_name=f"{name}-report", runtime=_lambda.Runtime.PYTHON_3_12, architecture=_lambda.Architecture.X86_64, handler="share_report.handler",
                code=_lambda.Code.from_asset(bundle(bundle_dir)), timeout=Duration.seconds(10), memory_size=256, log_group=rlog, reserved_concurrent_executions=5,   # a flood cannot use the account's concurrency
                environment={"FEEDBACK_TABLE": feedback_table_name, "LIMITS_TABLE": limits.table_name, "SHARE_BUCKET": bucket.bucket_name, "LINKS_TABLE": links.table_name},
                description="Report a shared video from its public page: form, limits, one row in the feedback table (R269)")
            report_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:PutItem"], resources=[f"arn:aws:dynamodb:{self.region}:{self.account}:table/{feedback_table_name}"]))   # write only
            limits.grant_read_write_data(report_fn)
            func.add_environment("REPORT_ENABLED", "1")   # the pages carry the "Report this video" link (share_page.render report_link)
            watch_fn.add_environment("REPORT_ENABLED", "1")
            report_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem"], resources=[links.table_arn]))   # is the share live? (the link record, read only)
            report_api = apigw2.HttpApi(self, "ReportApi", api_name=f"{name}-report", create_default_stage=True)
            report_api.add_routes(path="/report", methods=[apigw2.HttpMethod.GET, apigw2.HttpMethod.POST], integration=integrations.HttpLambdaIntegration("ReportInt", report_fn))
            stage_l1 = report_api.default_stage.node.default_child   # the platform's own ceiling in front of the function's counters: 5 requests a second, bursts of 10
            stage_l1.default_route_settings = apigw2.CfnStage.RouteSettingsProperty(throttling_rate_limit=5, throttling_burst_limit=10)
            report_origin = origins.HttpOrigin(Fn.select(2, Fn.split("/", report_api.api_endpoint)), protocol_policy=cf.OriginProtocolPolicy.HTTPS_ONLY)
            report_headers = cf.ResponseHeadersPolicy(self, "ReportHeaders", security_headers_behavior=cf.ResponseSecurityHeadersBehavior(
                content_type_options=cf.ResponseHeadersContentTypeOptions(override=True),
                referrer_policy=cf.ResponseHeadersReferrerPolicy(referrer_policy=cf.HeadersReferrerPolicy.NO_REFERRER, override=True),
                strict_transport_security=cf.ResponseHeadersStrictTransportSecurity(access_control_max_age=Duration.days(365), include_subdomains=True, override=True)))   # the function sets its own content security policy
            report_origin_policy = cf.OriginRequestPolicy(self, "ReportOriginPolicy", header_behavior=cf.OriginRequestHeaderBehavior.allow_list("CloudFront-Viewer-Address", "Accept-Language", "Content-Type"),
                                                          query_string_behavior=cf.OriginRequestQueryStringBehavior.all(), cookie_behavior=cf.OriginRequestCookieBehavior.none())
            dist.add_behavior("/report", report_origin, viewer_protocol_policy=cf.ViewerProtocolPolicy.HTTPS_ONLY, allowed_methods=cf.AllowedMethods.ALLOW_ALL, cache_policy=cf.CachePolicy.CACHING_DISABLED,
                              origin_request_policy=report_origin_policy, response_headers_policy=report_headers)

        auth = authorizers.HttpJwtAuthorizer("ShareJwt", f"https://cognito-idp.{self.region}.amazonaws.com/{user_pool_id}", jwt_audience=client_ids)
        api = apigw2.HttpApi(self, "ShareApi", api_name=name, cors_preflight=apigw2.CorsPreflightOptions(
            allow_origins=["*"], allow_headers=["Content-Type", "Authorization"], allow_methods=[apigw2.CorsHttpMethod.GET, apigw2.CorsHttpMethod.POST, apigw2.CorsHttpMethod.DELETE]))
        api.add_routes(path="/users/{user_id}/videos/{video_id}/share", methods=[apigw2.HttpMethod.GET, apigw2.HttpMethod.POST, apigw2.HttpMethod.DELETE],
                       integration=integrations.HttpLambdaIntegration("ShareInt", func), authorizer=auth)
        self.api_url = api.api_endpoint
        CfnOutput(self, "ShareApiUrl", value=api.api_endpoint)
        CfnOutput(self, "ShareBucketName", value=bucket.bucket_name, description="Pass to the main stack: -c shareBucket=<this> (account and video deletion take shared links back)")
        CfnOutput(self, "ShareHost", value=host)
        if report_api is not None:
            CfnOutput(self, "ShareReportApiUrl", value=report_api.api_endpoint, description="The public report route (reached on the share host as /report); rate limited")
        CfnOutput(self, "ShareDistributionId", value=dist.distribution_id)
        CfnOutput(self, "ShareLinksTable", value=links.table_name)
