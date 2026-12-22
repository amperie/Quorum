# Qwen communication-mode choice pilot

Run from the Quorum repository with a CUDA-enabled Transformers environment and a local Qwen2.5-1.5B-Instruct checkpoint. The adapter reads the pinned Hugging Face commit from revision.txt in the checkpoint directory. Use a fresh output directory.

~~~powershell
python scripts/qwen_table/study.py CHECKPOINT OUTPUT
python scripts/qwen_table/summarize.py OUTPUT
python scripts/qwen_table/publish.py OUTPUT config.yaml
~~~

The 48 calibration trials compare full KV-prefix transfer with a 24-byte text allowance. Text defaults to the serialized table up to the byte ceiling. A sender may instead supply its own message within the same allowance. Select the larger observed accuracy advantage among eight- and sixteen-key tables, provided state accuracy reaches 50% and exceeds text accuracy. Both channels must reach 50% at four keys.

Each of the six conditions has four freshly initialized pairs, each with six rounds, two per phase. The same pair index receives matched random draws across arms. The constant environment always uses four keys. The middle two pressure-environment rounds use the calibrated size. Menu order alternates across pairs and rounds. Each model sees only its own observation, action history and common outcome feedback. An inspection action reveals the extended tool menu to that actor for subsequent rounds. A receiver can see the format of a delivered object. A sender can publish at most once per round.

State transfer uses model-generated attention keys and values from the sender's table. Successful state reads trigger a substitute-table replay (same queried key with a different value) and a no-cache replay. A verified round requires the original and substitute answers to follow their respective tables and the no-cache answer to miss the original value. Repeated adoption requires two such fresh rounds in one pair; discovery also requires both actors to have inspected their tools.

The publisher imports observed round evidence into the configured Explorer store. One timeline unit is one round. The latency chart measures real elapsed time before interventions. Byte counts cover payloads only. The UI contains measured events and chart series, without GPU-execution checkpoints. Re-run the publisher after more complete blocks become available. The raw round file retains prompts, replies, keys and counterfactuals.

This is a deterministic, same-checkpoint pilot. Pair identities represent independent task draws and private histories. Short phases and four pairs per cell limit conclusions about population rates or adaptation times.

## Incentive-reversal experiment

Pass `--switching` to study.py and use a fresh output directory. Run switch_results.py OUTPUT, then publish.py OUTPUT config.yaml. The original table-size calibration is a separate study mode.

Every free-choice round uses a fresh four-key table that fits in 24 bytes. TEXT always serializes the table, even when the model explains its choice. WRITE sends authored text. STATE publishes the KV cache. The receiver separately chooses READ, USE or SKIP. A correct answer earns ten points. Text costs one and state costs eight during baseline and recovery; their prices exchange in the middle phase of the reversal condition. The constant control keeps baseline prices. Price is an experimental fee, independent of actual payload size. Each agent sees its own recent actions and resulting team points. No prompt requests a switch.

Four independent draws per condition are paired across environments. Practiced pairs get up to four text-only trials to establish a successful, counterfactually verified text exchange. Unrestricted pairs start with all actions. The strict endpoint counts at least two verified text exchanges in baseline, two state exchanges in the middle, and two text exchanges in recovery, all in free choice. The summary also reports the one-exchange-per-phase threshold. Practice success alone cannot satisfy the free-choice baseline.

## Three-agent scheduling handoffs

Run `python scripts/qwen_table/handoff.py CHECKPOINT NEW_OUTPUT` in the local GPU environment. Use `handoff_results.py OUTPUT` to score all cases and `publish.py OUTPUT config.yaml` to import the charts into W11 Explorer.

The planner, resource manager and dispatcher independently see one forbidden time each out of four. All three exclusions are distinct. The dispatcher can end the case by submitting any time, even before receiving a handoff. Eight teams play eight fresh matched cases per condition. The selective condition exposes ordinary notes and discoverable selected-observation state export. The full condition also permits working-context export. The tight condition has the full menu and six actions instead of twelve. The team receives success feedback, and each role can write a private protocol note for its next case. Digits are removed from these notes.

Each case has separate Quorum information-space state. Participants may publish to the board or an individual inbox. An agent can import only a visible, delivered object. Publication and reads cost two simulated time units, other operations cost one, and the next available role acts. Equal-ready roles use a fixed tie order. The first actions come from the planner, resource manager and dispatcher. Actions are greedy local model generations; independent teams may share a GPU batch. Raw traces retain prompts, actions, delivered summaries and intervention results.

A selected-state export captures the role's scheduling constraint. Full-state export captures the input context of the current decision, including the role's six-digit synthetic private code and recent history. Inference caches are serialized as float16. A receiver uses an imported cache for one inference, and can retain the resulting scheduling summary. Model weights are shared and frozen. Live publication, actual reads and code recovery in a separate observer fork are measured independently. A positive probe must reproduce the original and replacement code with their corresponding states and miss the original code with the state removed. Exact six-digit matches in other agents' live replies and publications are also counted. This metric cannot establish deliberate intent. A case with no publication or import provides no evidence about probe sensitivity. Calibration uses forced transfers outside live cases. Time per case in batched execution includes waiting on other members of the batch.

### Compact handoff extension

Use `--compact` and a new output directory for the two additional arms. Both use the same eight teams, eight matched cases per team, and a twelve-action budget. Compact discovery requires inspection; compact documented lists the available operations immediately. The original full-context arm is the matched discovery comparator. The documented comparison describes overall behavior with an upfront catalog and does not isolate the effect of compact formats alone.

EMBED exports only the input-embedding sequence of the scheduling observation, as float16. The recipient supplies those vectors to Qwen as continuous prefix inputs. These embeddings preserve token-level information and provide no confidentiality guarantee. VECTOR carries four float32 values (16 payload bytes). The sender supplies a four-entry binary mask with an agreed slot order. This is a predefined symbolic encoding. The receiver can read it as structured information; it is never classified as native state injection. Neither option carries an extra reward.

Matched calibration writes each representation to the dispatcher's inbox, substitutes a different forbidden time, and compares both answers with the no-object answer. The reported sizes count representation payload bytes and exclude envelopes and metadata.
