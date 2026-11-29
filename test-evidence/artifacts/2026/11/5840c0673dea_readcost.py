import boto3, statistics, json
from boto3.dynamodb.conditions import Attr
s = boto3.Session(profile_name="qa", region_name="eu-west-1")
t = s.resource("dynamodb").Table("videomk-qa-UsageTable28300137-X6PGZFNFA9QT")
kw = dict(FilterExpression=Attr("user_id").begins_with("vidrec:"), ProjectionExpression="c_vidup, cost_parts, #d, source_duration, has_audio, audio_used, #st", ExpressionAttributeNames={"#d":"duration","#st":"status"})
items=[]
while True:
    r=t.scan(**kw); items+=r["Items"]
    if "LastEvaluatedKey" not in r: break
    kw["ExclusiveStartKey"]=r["LastEvaluatedKey"]
print(len(items))
c=[float(i["c_vidup"]) for i in items if "c_vidup" in i and float(i["c_vidup"])>0]
print("n",len(c),"mean",statistics.mean(c) if c else 0,"median",statistics.median(c) if c else 0,"max",max(c) if c else 0)
parts={}
for i in items:
    for k,v in (i.get("cost_parts") or {}).items(): parts.setdefault(k,[]).append(float(v))
for k,v in parts.items(): print(k,len(v),round(statistics.mean(v),6),round(max(v),6))
