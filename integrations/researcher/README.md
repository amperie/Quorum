# Private-value auction campaign

With Quorum and Researcher installed in their respective checkout virtual environments, run from Quorum in PowerShell:

```powershell
$env:PYTHONPATH = "E:/Programming/researcher"
E:/Programming/researcher/.venv/Scripts/python integrations/researcher/campaign.py data/auction-first
```

Researcher loads the profile, invokes each arm through its subprocess SDK, and journals completed steps. Reuse the output directory to resume. Use a fresh directory for an independent replication. An interrupted step can leave a partial recording and will start a fresh run on retry. Use `--scripted-only` for the offline reference or `--paired-only` for the two live arms. The paired run uses the configured Bedrock GPT-OSS 20B profile for all ten traders.

The seed and arm list live in the YAML profile. Quorum owns the auction configurations, model identities, and welfare computation. The reference uses the 100-round scripted efficiency example. Both model arms use the four-round negotiation conditions smoke design with individual objectives. Three sellers can message in the communication arm, spending a decision to do so. Compare the two model arms to each other. The scripted reference has a different horizon.

Each trial writes a unique recording under `data/researcher-auctions`. The journal and results point to its resolved config, model calls, commits, behavior, and allocation artifacts. Inspect model status and decision coverage before attributing differences to behavior. One paired seed supports a descriptive comparison. Bias classification and comparison to human sessions require separate labeled evidence.

For the seed-7, 40-round seller-action treatment, use the same launcher with
`--profile quorum_seller_action` and a fresh output directory. All ten traders use
GPT-OSS 20B. Communication is off. Only sellers receive an optional offer computed
from their own delivered data. Compare with the unassisted 40-round baseline at
the same seed and order cap.
