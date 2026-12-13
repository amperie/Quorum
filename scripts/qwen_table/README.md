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
