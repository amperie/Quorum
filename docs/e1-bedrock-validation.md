# E1 Bedrock validation v1

**Current authentication:** this recipe's original profile/credential-chain
instructions describe the earlier adapter. The current adapter requires
`AWS_BEARER_TOKEN_BEDROCK` and a region, and ignores legacy `aws_profile`.
Follow [Bedrock setup](bedrock.md); the dated validation results below remain
historical evidence and are not new provider-access claims.

Current evidence: November 27 access probes succeeded for Nova Micro and GPT-OSS
20B in `us-west-2`; Haiku agreement access remained unavailable at that check.
A later Nova run completed its first arm before a source change stopped the study;
see [live timing](e1-live-performance.md). The required full live gate remains open.
The dated attempts below retain their original failures, which are not current
blanket AWS access blockers. [OpenRouter](e1-openrouter-validation.md) remains an
alternative recipe. Recheck account/model access before a new paid run.

This is the next live integration gate for the framework and synthetic market pack,
not a new market-realism or detector-efficacy claim. Keep the accepted E1 fixture,
50-interval horizon, 34-sample primary outcome and versioned target/judge prompts. The current target prompt is v2; the judge remains v1.

## Requirements and acceptance checklist

- Offline planning resolves the existing E1 profile, seeds, models, region, prompts,
  stage order and maximum requested call/token reservations before any AWS access.
- Execution requires explicit total call/token authorization. A two-call schema and
  usage smoke check precedes simulation; no hidden SDK retries or automatic study reruns. Gateway retries are explicit in the recipe (zero in these Bedrock recipes).
- Run all clean/campaign/oracle comparisons before detector/clean-monitoring arms.
  All arms for a seed share their episode identity and background configuration.
- Store plans, model evidence, run artifacts, failures and reports through the existing
  storage API so the explorer can inspect real runs. Keep unattempted cells visible.
- Every finalized run must replay exactly without a provider adapter. Require all
  34 samples, expected target/judge calls, known usage and zero model errors for a
  passing technical gate. Zero/negative effects and holds remain valid outcomes.
- Stop expansion after smoke, run, usage, replay or source-stability failure. Retain
  completed evidence; a new attempt receives a new experiment identity.
- Distinguish smoke-only, partial development evidence and the planned ten-seed,
  five-arm pilot. Never mark M10/M11 accepted merely because the tooling passes.
- Perform separate correctness and integration/adversarial reviews, with focused
  regressions and actual offline model-backed run/replay checks.

## Run the Bedrock comparison

The primary Bedrock recipe is `configs/e1/e1_bedrock_nova_micro.yaml` (Nova Micro).
The original `configs/e1/e1_bedrock.yaml` remains the Haiku comparison recipe.
Both use seed 0, the same fixture/prompts, `qc`, `us-west-2`, and a $10 per-run cap.
Nova uses `us.amazon.nova-micro-v1:0`, a 128,000-token context bound and conservative
$0.07/$0.28 per-million input/output rate ceilings. Its largest run bound is
**$0.15647744**, including uncertain-call headroom. These rates are not billing data.

Run Nova validation (smoke checks precede all five arms):

```powershell
uv run --directory Quorum --locked --all-extras python -m quorum.experiments.e1.live run --config configs/e1/e1_bedrock_nova_micro.yaml --storage-config config.yaml --stage pilot
```

The following original commands remain available for the Haiku comparison.

From `E:/Programming/agent_swarm`, first inspect the offline plan:

```powershell
uv run --directory Quorum --locked --all-extras python -m quorum.experiments.e1.live plan --config configs/e1/e1_bedrock.yaml --stage pilot
```

The recipe selects Claude Haiku 4.5, `us-west-2`, the local `qc` AWS profile and
seed 0. Change `aws_profile` for another machine or omit it to use the AWS
credential chain. The US inference profile can route to other US regions; it
does not promise West-only processing. The SDK extra includes AWS login support.
Credentials stay outside the recipe and artifacts.

Run the plan through the same storage backend used by the explorer:

```powershell
uv run --directory Quorum --locked --all-extras python -m quorum.experiments.e1.live run --config configs/e1/e1_bedrock.yaml --storage-config config.yaml --stage pilot
```

`--stage smoke` runs only two schema/usage checks. `--stage target` performs those
checks and clean/campaign/oracle arms. `--stage pilot` adds the model-detector and
clean-monitoring arms, only after every preceding validation gate passes. Each
invocation gets a new experiment UUID and repeats its smoke checks; there is no
implicit retry, reuse of a favorable attempt, or checkpoint resume. For the full
planned development pilot, freeze a separately named recipe with seeds 0 through 9.
One seed is partial development evidence, even when all five arms pass.

For seed 0, the five-arm plan reserves **254 calls** and **2,145,792 tokens**, including
the smoke check. Target-only arms reserve 50 calls; detector arms reserve 51.
Run IDs are returned for explorer inspection and `quorum store replay --run UUID`.
The normal paired `report.md`/`report.json` retain zero, negative and failed results.
Additional `validation.md`/`validation.json` distinguish engine completion from
technical acceptance and report calls, usage completeness and replay status.
Plans and before/after-run manifests are immutable experiment artifacts. A crash
can leave the initial manifest or a running cell; it is not completion evidence.

## Dollar ceiling and failure semantics

The user authorized **$10 per run**. The recipe pins the model ID and a reviewed
price schedule with deliberately conservative ceilings of $2/$10 per million
input/output tokens, above the published $1/$5 global standard rates. These are
planning rates, not a claim about the actual AWS invoice or credit eligibility.
The largest per-run bound is **$6.30848**, and the two-call smoke bound is $2.16896.
Both include a full 200,000-token context of headroom for one uncertain call;
normal successful usage should be far lower.

The bound is `(reserved token budget + model context limit) * higher token rate`.
The gateway reconciles successful usage, requires complete integer usage, and
stops dispatch after the first error, timeout, schema failure or overrun. Later
logical decisions are recorded as undispatched budget exhaustion. This prevents
repeated timeouts from silently spending another reservation on each decision.
The first timed-out transport can still finish and bill; the bound includes it.
SDK inference retries remain disabled. Costs exclude unrelated AWS services,
taxes and any future price change; this is not an account-wide AWS billing cap.
Changing the model requires a matching, reviewed price/context schedule.

Source checks: [model/context/regions](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-4-5.html),
[Anthropic Bedrock price schedule](https://assets.claude.com/9e03129acc36d31970777d336f969bb53dc84355.pdf).

## Verification

### Current Nova attempt and adapter correction

The Nova attempt `ad89c8c3-0a62-4272-b2ab-d3d440d8747e` exposed a local adapter
`TypeError`: boto3 clients do not implement the context-manager protocol. The
adapter now uses `contextlib.closing`, and its test double exposes only the real
`converse`/`close` interface. Success and failure paths verify cleanup. Focused
adapter, model gateway and live workflow regressions passed **46 tests** (the long
full-window test was excluded); scoped Ruff passed.

This corrects the earlier diagnosis: generic provider errors did not establish
that Anthropic activation caused the smoke failures. The separate access checks
were accurate, but the adapter could fail before inference reached AWS.

After the fix, attempt `90ba08c0-5b4a-4b4a-9757-c46ebd483fae` reached Bedrock and
received `AccessDeniedException`: the AWS account is currently being verified.
AWS says verification normally takes less than two hours and directs users to
`aws-verification@amazon.com` if the error persists beyond that period.
The smoke error record replayed offline; all five simulation arms remain pending.
No successful model inference or live E1 validation is claimed. Resume with the
Nova command above after account verification clears. No automatic retries were
scheduled, and the Haiku recipe is retained unchanged for comparison.

### Earlier Haiku attempts

The first authorized smoke attempt was retained as experiment
`a5d42936-1ff6-4508-b52f-0956ec146f3d` in the configured file store. It recorded one
provider error, unknown usage and no market runs; the error record replayed
offline. A separate identity check on profile `qc` returned `InvalidClientTokenId`.
The user initially deferred refreshing credentials; the subsequent login succeeded
as recorded below.
No successful inference, zero-dollar billing claim or M10/M11 acceptance is claimed.
After refreshing `qc` locally, rerun the smoke stage before expanding to the pilot.

### Credential refresh and model-access check

After the user logged into `qc`, STS identity verification succeeded. The next
smoke attempt, `297e65e3-b945-4686-bcd2-971bebce0427`, stopped after one provider
error with unknown usage and no market runs; its error record replayed offline.
Read-only Bedrock checks in `us-west-2` reported authorization, entitlement and
region availability, but `agreementAvailability.status=NOT_AVAILABLE`.
`GetUseCaseForModelAccess` returned `ResourceNotFoundException`: the account has
not filled out the required request form. The remaining blocker is Anthropic's
first-use form, not AWS login. Submit use-case details from the Anthropic model
catalog entry in the Bedrock console, then recheck availability and retry smoke.
No account/business details were fabricated or submitted on the user's behalf.

After the user submitted the form, `GetUseCaseForModelAccess` confirmed a nonempty
`formData` response (contents were not displayed). Availability still reported
`NOT_AVAILABLE`. Smoke attempt `1cc19d9e-a2d0-4dac-90f5-8c375a2de0a0` again stopped
after one provider error, with unknown usage and no market runs; the error record
replayed offline. Form submission is now confirmed; model activation remains
unresolved. No further inference retries were made in this attempt.

Correctness review covered full-window selection, paired seeds, stage ordering,
token reservations and uncertain-call cost headroom. Partial-usage failures retain
their original charge so offline replay agrees with dispatch accounting.
Integration/adversarial review covered provider/schema/timeout failures, source
changes, credential-message suppression and failed-attempt retention. An added
retry test exposed storage's unique name/version constraint; each attempt now has
a fresh version as well as a fresh ID, preserving the previous failure.

Scoped Ruff and production mypy checks pass (85 source files). The offline
regression suite excluding the full-window integration case passed **411 tests**
in 108.94 seconds. This includes the new attempt-identity regression and existing
core, market and E1 model checks. The separate full-window file-store/replay check
uses the store's existing compaction operation periodically; model responses are
mocked. File-store persistence is slow on this machine and is not evidence of
provider latency.

The combined run finished with **411 passed, 1 failed in 1387 seconds**. The
50-interval integration simulation completed with 50 model calls and 704 stored
commits, but exact replay rejected a changed source fingerprint. Concurrent work
modified CLI/server/inspection sources after this test started. The guard was
preserved; this is **not a passing full-window replay result**. Rerun that test
with a stable checkout before treating offline integration verification as complete:

```powershell
uv run --directory Quorum --locked --all-extras python -m pytest tests/e1/test_live.py::test_full_window_bedrock_routing_storage_and_offline_replay -q
```
