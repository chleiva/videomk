# Runbook: AWS AI services opt-out (R353)

**Status: written, NOT applied. The lead applies it (management account of the AWS Organization). Nothing in this repository calls AWS for it.**

Why: AWS may use content processed by some AWS AI services (Polly, Transcribe, Rekognition, Comprehend, Textract, Translate and others on the AWS list) to develop and improve those services, and to train them in other regions, unless the organisation opts out. `docs/LEGAL_PUBLISHED_2026-12-01.md` says the opt-out is off; `docs/gdpr/05_PROCESSOR_AND_TRANSFER_REGISTER.md` rows 4 and 5 carry the to-do. VideoMK uses Polly (narration text) and Transcribe (long-video sound). Amazon Bedrock model calls are not part of this setting (Bedrock does not use inputs or outputs to train models: AWS Bedrock data protection page; verify the current wording when applying). The service list and the policy syntax below are from general knowledge of the AWS Organizations documentation, not read in this session: **check them against the current AWS page "AI services opt-out policies" before applying.**

## Preconditions
1. The accounts (stage accounts, see `backend/stages.json`) are members of an AWS Organization, and you can sign in to its **management account** (policies are created and attached there only). If the account is standalone, there is no organization: create one (`aws organizations create-organization --feature-set ALL`) and invite the stage accounts, or ask AWS Support how to opt out for a single account. Do not do this without the owner's say-so.
2. All features are enabled in the organization (not "consolidated billing only"): `aws organizations describe-organization` shows `"FeatureSet": "ALL"`.

## Steps (CLI, run in the management account; replace the placeholders)
```
# 1. the root id
aws organizations list-roots                                  # note "Id": r-xxxx

# 2. enable the policy type once
aws organizations enable-policy-type --root-id r-xxxx --policy-type AISERVICES_OPT_OUT_POLICY

# 3. create the policy from the JSON below (save it as ai-optout.json)
aws organizations create-policy --name videomk-ai-services-opt-out \
  --description "Opt out of AWS AI service content use for service improvement (VideoMK GDPR R353)" \
  --type AISERVICES_OPT_OUT_POLICY --content file://ai-optout.json     # note "PolicyId": p-xxxx

# 4. attach to the root (covers every member account) or to one account id
aws organizations attach-policy --policy-id p-xxxx --target-id r-xxxx

# 5. verify per member account (the effective policy must show optOut)
aws organizations describe-effective-policy --policy-type AISERVICES_OPT_OUT_POLICY --target-id <account-id>
```

## The policy JSON (`ai-optout.json`)
```json
{
  "services": {
    "default": {
      "opt_out_policy": {
        "@@assign": "optOut"
      }
    }
  }
}
```
`default` applies to every AI service that supports the policy, including those added later. To opt out only some services, name them instead of `default` (for example `"polly"`, `"transcribe"`, `"rekognition"`) with the same `opt_out_policy` block.

## After applying
1. Run step 5 for the QA/production account and keep the output in the evidence log: `scripts/record_test_run.py --by <lead> --label aws-ai-optout --manual --result pass --notes "effective policy shows optOut for <account>" --artifact <saved output>`.
2. Update `05_PROCESSOR_AND_TRANSFER_REGISTER.md` rows 4 and 5 (remove the TO DO) and the privacy policy sentence if it says the opt-out is off.
3. Rollback: `aws organizations detach-policy --policy-id p-xxxx --target-id r-xxxx`. Nothing in VideoMK depends on it; opting out has no effect on how the services work for us.
