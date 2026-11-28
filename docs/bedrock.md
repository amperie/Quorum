# AWS Bedrock inference

Install with `uv sync --locked --extra bedrock` (include other extras you use).
Authenticate through the normal Boto3 credential chain: environment variables,
an AWS profile/SSO session, or an IAM role. No credentials belong in run YAML.
Alternatively, set `AWS_BEARER_TOKEN_BEDROCK` to a Bedrock API key (Boto3 >=1.39;
the locked SDK supports this). See `.env.example` for all authentication options.
Copy it to `.env`, uncomment and fill only the option you use, then load it with
`uv run --env-file .env --locked python -m quorum run --config PATH --output NEW_PATH`.
The directory `quorum run` CLI does not automatically load `.env`; the installed
`q` wrapper does, and storage/UI commands load their configured secrets file. `AWS_DEFAULT_REGION` and `AWS_PROFILE`
provide defaults when the corresponding YAML settings are omitted.
The calling identity needs `bedrock:InvokeModel` and access to the chosen model;
model availability and inference-profile requirements depend on the AWS region.

In an existing market or E1 configuration, replace `scenario_params.market.models`
(E1) or `scenario_params.models` (market) with:

```yaml
provider: bedrock
model: YOUR_BEDROCK_MODEL_OR_INFERENCE_PROFILE_ID
live: true
aws_region: us-west-2
# aws_profile: research
input_token_limit: 4096
max_output_tokens: 128
```

E1's `scenario_params.judge` accepts the same configuration. Omit `endpoint`.
When region/profile are omitted, Boto3 uses its normal defaults. Select a model
supporting Converse text messages, system instructions, and temperature.
Validate the edited profile with `uv run --locked python -m quorum validate --config PATH`;
run it with `uv run --locked python -m quorum run --config PATH --output NEW_PATH`.
Set `engine.model_budget` explicitly before running live calls.

The adapter requests JSON in a system instruction; the existing gateway validates
the returned object. This is not provider-enforced structured output. Converse
input/output usage is recorded, automatic SDK retries are disabled, and replay
does not construct an AWS client. Converse does not return a resolved model version,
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
