### Why one vision-language model (Qwen3-VL) instead of CLIP or BLIP
- **CLIP** only scores image-text similarity; it cannot explain, count, or apply security policy.
- **BLIP** captions single frames without temporal tracking or structured alert reasoning.
- **Qwen3-VL** processes sequential timestamped frames with bounded rolling memory and flight telemetry in a single prompt, outputting structured JSON logs, evidence-backed alerts, and conversational Q&A.

### Scaling & Safeguards
- **Motion gate:** Pixel-difference check skips static empty windows before calling the VLM.
- **Bounded memory:** Constant prompt size (<=120-word rolling summary + active entities + recent alerts) scales to multi-hour patrols.
- **Anti-hallucination:** Alerts require concrete visual evidence and `confidence >= 0.4`; hard telemetry hazards (low battery, altitude > 120m, GPS loss) run deterministically without LLM latency.
