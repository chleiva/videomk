"""One invoke permission per function on the main API, instead of one (or two) per route.

`apigw.LambdaIntegration(fn)` adds an AWS::Lambda::Permission for every method it is bound to, and a second one for the console's Test button. The main stack has about ninety
routes on about twenty functions, so those permissions alone were 87 of CloudFormation's 500 resources per stack (the prod main stack stood at 496 on 3 Dec 2026). With
`scope_permission_to_method=False` the construct writes ONE permission per function and API (source: any stage, method and path of THIS API), which is what every route of the main
stack uses. Nothing else may invoke the function: the source is still this one API. `tests/test_stage_names_r265.py` holds the budget (490 at most: ten in hand).
"""
from aws_cdk import aws_apigateway as apigw, aws_lambda as _lambda


def lambda_integration(fn: _lambda.IFunction) -> apigw.LambdaIntegration:
    return apigw.LambdaIntegration(fn, proxy=True, allow_test_invoke=False, scope_permission_to_method=False)
