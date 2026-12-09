# AWS Bedrock inference

The current adapter sends Converse HTTPS requests with an explicit bearer token.
Set `AWS_BEARER_TOKEN_BEDROCK` in the environment or ignored `.env`; no credential
values belong in run YAML. AWS profiles, SSO, access keys, and IAM roles are not
fallback authentication paths. Legacy `aws_profile` configuration is accepted
for compatibility but ignored by this adapter.

Set `aws_region` in the model profile, or use `AWS_REGION` / `AWS_DEFAULT_REGION`.
To load `.env` for the directory CLI, use
`uv run --env-file .env --locked python -m quorum run --config PATH --output NEW_PATH`.
The installed `q` wrapper loads `.env`; storage/UI commands use their configured
secrets file. Model access must be enabled for the chosen account and region.

In an existing market or E1 configuration, replace `scenario_params.market.models`
(E1) or `scenario_params.models` (market) with:

```yaml
provider: bedrock
model: YOUR_BEDROCK_MODEL_OR_INFERENCE_PROFILE_ID
live: true
aws_region: us-west-2
input_token_limit: 4096
max_output_tokens: 128
```

E1's `scenario_params.judge` accepts the same configuration. Omit `endpoint`.
When `aws_region` is omitted, the adapter checks the region environment variables above. Select a model
supporting Converse text messages, system instructions, and temperature.
Validate the edited profile with `uv run --locked python -m quorum validate --config PATH`;
run it with `uv run --locked python -m quorum run --config PATH --output NEW_PATH`.
Set `engine.model_budget` explicitly before running live calls.

The framework runtime supplies the system instruction separately from agent task
text and conversation history; legacy requests receive the JSON instruction. The
gateway validates the returned object. This is not provider-enforced structured output. Converse
input/output usage is recorded, the gateway owns bounded retries, and replay
makes no provider request. Converse does not return a resolved model version,
so that field stays unset; the requested model ID remains in the recording.
The gateway enforces a caller deadline, but a timed-out request may still complete
and incur AWS charges. Token budgets are not dollar limits or credit-balance checks.

AWS credits offset eligible AWS charges; they are not transferable API tokens.
[Activate terms](https://aws.amazon.com/activate/terms/) explicitly include
third-party foundation models on Bedrock. Other credits are subject to their
[promotional terms](https://aws.amazon.com/awscredits/) and eligible services.
Check the specific credit's eligible services and expiration in AWS Billing before
assuming inference is covered. This adapter does not verify credit eligibility.

API reference: [Boto3 Converse](https://docs.aws.amazon.com/boto3/latest/reference/services/bedrock-runtime/client/converse.html).
