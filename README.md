# WithYou for Python

Python client for the [WithYou](https://withyou-ai.com) API. Talk to your avatars in text, manage their voices, and read your plan, credits and usage.

## Install

```bash
pip install git+https://github.com/WithYou-AI/withyou-python
```

Python 3.9 or newer.

## Start

Create an API key in the WithYou API console and keep it on your server.

```python
from withyou import WithYou

client = WithYou(api_key="wy_live_...")
```

Without `api_key`, the client reads the `WITHYOU_API_KEY` environment variable.

## Reasoning: talk to an avatar

```python
avatar = client.avatars()[0]
answer = client.chat(avatar["id"], "Hi, how was your day?", timezone="Europe/Warsaw")

print(answer["reply"], answer["emotion"], answer["credits"])
```

The avatar remembers each conversation, like in the app. `timezone` is optional and tells the avatar the time of day.

## Speaking: voices

```python
for voice in client.voices():
    print(voice["id"], voice["name"], voice["provider"], voice["usd_per_hour"])

voice = client.add_voice("Ava", voice_id="<voice id at the provider>", provider="elevenlabs")
client.voice_sample(voice["id"], save_to="ava.mp3")
client.delete_voice(voice["id"])
```

- `provider` is `elevenlabs` (default) or `cartesia`. `voice_id` is the ID the provider gives the voice.
- Every account has the voice `voice_default`. It cannot be deleted.
- A voice has no language setting. It speaks every supported language.
- `client.voice_prices()` returns the price of each provider for one hour of conversation and how many minutes of that hour the avatar speaks on average.

## Avatars

```python
client.avatars()
```

Returns your avatars as `[{"id": ..., "name": ...}]`.

## Billing: plan, credits and usage

```python
account = client.account()
print(account["plan"], account["credits"], account["minutes_left"])

usage = client.usage(days=30)
print(usage["credits"], usage["replies"], usage["breakdown"], usage["failures"])
```

`usage` takes `days` (7, 30 or 90), `mode` (`all`, `quality`, `fast`), `service` (`all`, `conversation`, `voice`) and `this_key=True` to count only requests made with the key you are using.

## Errors

A failed request raises `WithYouError` with `status` and `message`.

```python
from withyou import WithYou, WithYouError

try:
    client.chat("<avatar id>", "Hello")
except WithYouError as error:
    print(error.status, error.message)
```

| Status | Meaning |
|---|---|
| 401 | The key is wrong or revoked. |
| 402 | No credits left, or the key reached its monthly limit. |
| 403 | The key has no access to this endpoint. |
| 404 | No avatar or voice with this ID on your account. |
| 409 | Voice limit reached, or the default voice cannot be deleted. |
| 422 | A missing or wrong parameter, or the provider has no voice with this ID. |
| 502 | The voice sample could not be generated. Try again in a moment. |

## Supported languages

English, Polish, German, Spanish, French, Italian, Turkish, Portuguese, Dutch, Russian, Ukrainian, Japanese, Korean, Chinese, Hindi, Arabic, Danish, Finnish, Norwegian, Indonesian, Vietnamese, Bengali, Marathi.

## License

MIT
