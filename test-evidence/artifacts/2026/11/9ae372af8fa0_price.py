import boto3, json
p = boto3.Session(profile_name="qa", region_name="us-east-1").client("pricing")
def q(service, filters, show=None):
    tok=None; out=[]
    while True:
        kw=dict(ServiceCode=service, Filters=[{"Type":"TERM_MATCH","Field":k,"Value":v} for k,v in filters.items()], MaxResults=100)
        if tok: kw["NextToken"]=tok
        r=p.get_products(**kw)
        for s in r["PriceList"]:
            d=json.loads(s); at=d["product"]["attributes"]
            for t in d["terms"].get("OnDemand",{}).values():
                for pd in t["priceDimensions"].values():
                    out.append((at.get("usagetype"), pd["unit"], pd["pricePerUnit"]["USD"], pd["description"][:90]))
        tok=r.get("NextToken")
        if not tok: break
    return out
for ut in ["EU-Fargate-vCPU-Hours:perCPU","EU-Fargate-GB-Hours","EU-Fargate-ARM-vCPU-Hours:perCPU","EU-Fargate-ARM-GB-Hours"]:
    for x in q("AmazonECS",{"regionCode":"eu-west-1","usagetype":ut}): print(x)
print("--- transcribe")
for x in q("transcribe",{"regionCode":"eu-west-1"})[:40]: print(x)
