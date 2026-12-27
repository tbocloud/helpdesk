# AI: the TBO AI gateway

Every AI call in TBO Support goes through one gateway, `https://api.teambackoffice.com/apps` (repo `tbocloud/tbo_ai`, `app/app_gateway.py`). There is no AI models page and no Settings → AI providers. Models, provider keys and spending are managed on the gateway.

## The connection
Two fields in HDS Hub Settings: `gateway_url` and `gateway_key`. System Managers change them with:

`POST /api/method/helpdesk.api.ai_models.save_gateway` with `{"values": {"url": "...", "call_key": "..."}}`

It saves only when the gateway answers its health check and takes the key. The key is never returned.

To go back to a LiteLLM gateway, send its address and an empty `call_key`. TBO Support then makes its own key there, if TBO Desktop Settings holds that gateway's admin key.

## Which model a job uses
`ai_jobs` in HDS Hub Settings: one row per job with `model` and `backup_model`. Both must be served by the gateway and ticked `listed` in HDS Model Pricing. The jobs are listed in `helpdesk/ai_engine.py`. A job without a row uses `deepseek-flash`, then `qwen3.8-flash`. OpenAI models are for voice only.

## When a call fails
- The job's backup model is tried.
- If the gateway itself is down, the AI waits. No provider is called directly. The managers are told once in 6 hours, and triages that failed run again when the gateway answers.
- `helpdesk.ai_models.watch` runs hourly and alerts when a model fails too often or nears its monthly token limit.

## What is recorded
Each call is a row in HDS AI Usage Log: job, model, speed, tokens, cost, and the kind of error. No prompt or customer text. Quality events (answered, handed over, no source) are in HDS AI Quality Event.

[ai-providers.md](ai-providers.md) describes how `call_haiku` maps requests, fails over and recovers.
