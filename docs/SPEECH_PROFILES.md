# Speech verification profiles

Kakapo selects a local worker through the project's normal model and licence policy. A separate profile determines which conclusions the reviewer can draw from its measurements. An installed voice model can still generate audio when a reviewer lacks a profile.

- A speaker profile matches the declared embedding space and vector dimension. Different models may share a space only when their vectors use the same weights and aggregation method.
- An emotion profile matches the plugin ID and its entire set of labels. You can map requested moods to the provider's vocabulary. Studio and MCP abstain from uncalibrated voice and emotion judgments.
- A recognizer profile matches the plugin ID. The shared fallback tolerance applies to differences between comparable spoken units. The rate check runs only for a language listed in that profile. An empty reading of meaningful speech cannot pass. A reference without comparable words stays unverified.

These settings leave the protection of existing recordings, signal faults, reference leakage checks and fitted identity models intact. A high similarity score cannot authorize replacing a voice.

## Adding local calibration

Use the [bundled profiles](../src/kakapo/reviewer/speech_profiles.json) for reference. Set the environment variable `KAKAPO_SPEECH_PROFILES` to an absolute path to a JSON file, then restart the host. Only include the groups you wish to change. Each named entry replaces a whole profile. Omit the bundled file's `defaults` section. A malformed file, relative path, or file larger than 64 KiB produces a warning and leaves all bundled profiles in effect.

The following numbers illustrate the format. Calibrate them against labeled recordings before using them to evaluate a new model.

```json
{
  "schema": "kakapo.speech-profiles/1",
  "speakers": {
    "example.speaker:v2": {
      "dim": 256,
      "weak": 0.42,
      "separation": 0.08,
      "neutral": 0.8,
      "expressive": 0.72
    }
  },
  "emotions": {
    "example.actor": {
      "labels": ["plain", "animated"],
      "aliases": {"excited": "animated"},
      "neutral": "plain",
      "strong": 0.8,
      "weak": 0.1,
      "contrast": 0.25,
      "rise": 0.2
    }
  },
  "recognizers": {
    "example.transcriber": {
      "error": 0.2,
      "units_per_second": {"fr": 4.8}
    }
  }
}
```

For speakers, Studio checks the weak-match cutoff and the separation between candidates. MCP compares the take with the neutral or expressive threshold. For emotions, Studio flags a strong competing label only with a weak target and enough contrast against the reference. MCP also considers how much the requested label rose above the reference. The neutral label is optional.

For recognition, `error` is the maximum tolerated fraction of mismatched units for book flags and MCP failures. Smaller differences still prompt review in MCP. Use lowercase primary language tags for `units_per_second` and an empty object to disable absolute rate judgments for that recognizer. Use `*` for the fallback recognizer. These settings leave the fixed benchmark fixtures in the model verification CLI unchanged.
