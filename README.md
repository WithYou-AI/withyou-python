# WithYou for Python

Python client for the [WithYou](https://withyou-ai.com) API. Talk to your avatars by voice or text and get their live video, manage voices, and read your plan, credits and usage.

## Install

```bash
pip install "withyou[video] @ git+https://github.com/WithYou-AI/withyou-python"
```

Without the avatar's video, `pip install git+https://github.com/WithYou-AI/withyou-python` is enough.

Python 3.9 or newer.

## Start

Create an API key in the WithYou API console and keep it on your server.

```python
from withyou import WithYou

client = WithYou(api_key="wy_live_...")
```

Without `api_key`, the client reads the `WITHYOU_API_KEY` environment variable. Creating the client checks the key and the connection; the answer is in `client.connection`.

### Buffer

```python
client = WithYou(api_key="wy_live_...", buffer=3)
...
client.close()
```

`buffer` is the number of pods kept running for you, so avatars start at once. Default 0: no buffer. One pod holds 2 avatars. A pod in the buffer is billed as 2 avatars per hour, also when nobody talks. The client keeps the buffer alive while your program runs; `client.close()` ends it at once, otherwise it ends 2 minutes after the program stops.

## Full flow

One call: what the user says goes in, the avatar's video comes out.

```python
import asyncio

from withyou import WithYou

client = WithYou(api_key="wy_live_...")
AVATAR = "<avatar id>"


async def main():
    async for frame in client.conversation(AVATAR, microphone()):
        show(frame)


asyncio.run(main())
```

- `microphone()` is your async generator. It gives the sound in pieces: 16 kHz, mono, 16-bit PCM.
- It can also give text: every `str` is taken as a message the user typed. `client.conversation(AVATAR, ["Hello!"])` works too.
- Each `frame` is one picture of the avatar: `frame.to_image()` (Pillow) or `frame.to_ndarray()` (NumPy).
- The first frame comes when the avatar is ready. This can take up to a minute; with a buffer it takes a few seconds.
- It runs at the same speed as the WithYou app: the avatar starts speaking in about a second after the user stops.
- `on_event=print` gives what was heard (`heard`), when the avatar starts speaking (`speaking`) and the whole reply (`reply`).
- `reasoning` is optional: `reasoning_quality` or `reasoning_fast`.

## Block by block

The same flow as four streams. Each one is an async generator, so your code fits between any two. The sound passes through your program here, so this way is slower than `conversation`.

```python
async def printed(label, blocks):
    async for block in blocks:
        print(label, block)
        yield block


async def main():
    heard = printed("heard", client.listen_stream(microphone()))
    reply = printed("reply", client.chat_stream(AVATAR, heard))
    voice = printed("voice", client.speak_stream(reply))

    async for frame in client.avatar_stream(AVATAR, voice):
        show(frame)
```

| Call | Takes | Gives |
| --- | --- | --- |
| `listen_stream(audio, language="en")` | sound pieces, 16 kHz mono 16-bit PCM | `{"text", "language", "final"}` while the user speaks; `final` marks the end of a sentence |
| `chat_stream(avatar, heard, reasoning=None, timezone=None)` | blocks from `listen_stream`, or plain strings | `{"text", "emotion", "language", "last"}`; the last block also has `reply` and `credits` |
| `speak_stream(reply, voice="voice_default")` | blocks from `chat_stream`, or plain strings | `{"audio", "sample_rate", "emotion", "last"}`; sound is 24 kHz mono 16-bit PCM |
| `avatar_stream(avatar, voice=())` | blocks from `speak_stream` | video frames, all the time |

A new message sent while the avatar is still answering stops the old answer. The avatar is billed per hour while `avatar_stream` is open.

## Listening: speech to text

```python
heard = client.listen("question.mp3")
print(heard["text"], heard["language"], heard["seconds"], heard["credits"])
```

`listen` takes a file path or bytes. Common formats work (MP3, WAV, M4A, WebM), up to 20 MB; pass `content_type` for formats other than MP3. The language is recognised on its own.

## Reasoning: talk to an avatar

```python
avatar = client.avatars()[0]
answer = client.chat(avatar["id"], "Hi, how was your day?", timezone="Europe/Warsaw")

print(answer["reply"], answer["emotion"], answer["credits"])
```

The avatar remembers each conversation, like in the app. `timezone` is optional and tells the avatar the time of day. `emotion` and `language` in the answer can be `None`; `speak` then uses the neutral emotion. `reasoning` is optional: `reasoning_quality` or `reasoning_fast`, used for this message only.

Choose how the avatar thinks for a message:

```python
for option in client.reasoning():
    print(option["id"], option["name"], option["usd_per_hour"])

answer = client.chat("<avatar id>", "Hello", reasoning="reasoning_fast")
```

The options are `reasoning_quality` (High quality, default) and `reasoning_fast` (Fast). The price is for one hour of conversation, with memory and agents.

## Speaking: text to speech and voices

```python
client.speak("It is so good to see you!", voice="voice_default", emotion="excited", save_to="hello.mp3")
```

`speak` returns MP3 bytes. `emotion` is `neutral` (default), `calm`, `content`, `excited`, `sad`, `angry` or `scared`. `language` is optional. Up to 2,000 characters in one call.

Manage your voices:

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

Returns your avatars as `[{"id": ..., "name": ...}]`. `client.avatar_price()` returns the price of one hour of a live avatar.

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
| 404 | No avatar, voice or reasoning with this ID on your account. |
| 413 | The recording is larger than 20 MB. |
| 409 | Voice limit reached, or the default voice cannot be deleted. |
| 422 | A missing or wrong parameter, or the provider has no voice with this ID. |
| 502 | The voice sample could not be generated. Try again in a moment. |

## Supported languages

English, Polish, German, Spanish, French, Italian, Turkish, Portuguese, Dutch, Russian, Ukrainian, Japanese, Korean, Chinese, Hindi, Arabic, Danish, Finnish, Norwegian, Indonesian, Vietnamese, Bengali, Marathi.

## License

MIT
