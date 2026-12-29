module.exports = {
  ANIMATIONS: [
    { value: "line", label: "line · живая линия" },
    { value: "dots", label: "dots · волна из точек" },
    { value: "border", label: "border · живой контур" },
    { value: "sonar", label: "sonar · сонар" },
    { value: "orb", label: "orb · орб" },
  ],
  MODES: [
    { value: "auto", label: "auto · вопрос → быстрый ответ, действие → OpenCode" },
    { value: "fast", label: "fast · только быстрые ответы" },
    { value: "action", label: "action · всегда действие через OpenCode" },
  ],
  CONFIRM: [
    { value: "dangerous", label: "dangerous · только опасные" },
    { value: "all", label: "all · всегда" },
    { value: "never", label: "never · никогда" },
  ],
  TTS: [
    { value: "sapi", label: "sapi · Windows" },
    { value: "piper", label: "piper" },
    { value: "silero", label: "silero · Russian" },
    { value: "none", label: "none · без озвучки" },
  ],
  SLOTS: 8,
}
