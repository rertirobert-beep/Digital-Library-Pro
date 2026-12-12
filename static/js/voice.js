(function () {
  const LANG_MAP = {
    kk: "kk-KZ",
    ru: "ru-RU",
    en: "en-US",
  };

  document.addEventListener("DOMContentLoaded", function () {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

    document.querySelectorAll("[data-voice-btn]").forEach((btn) => {
      const form = btn.closest("[data-voice-form]");
      const input = form ? form.querySelector("[data-voice-input]") : null;
      if (!form || !input) return;

      let recognition = null;
      let listening = false;
      const origPlaceholder = input.placeholder;

      btn.addEventListener("click", function () {
        if (!SpeechRec) {
          alert(btn.dataset.unsupportedText || "Voice search is not supported in this browser.");
          return;
        }

        if (listening && recognition) {
          recognition.stop();
          return;
        }

        recognition = new SpeechRec();
        recognition.lang = LANG_MAP[btn.dataset.lang] || "ru-RU";
        recognition.interimResults = false;
        recognition.maxAlternatives = 1;

        recognition.onstart = function () {
          listening = true;
          btn.classList.add("listening");
          input.placeholder = btn.dataset.listeningText || "Listening...";
        };

        recognition.onresult = function (event) {
          const transcript =
            event.results &&
            event.results[0] &&
            event.results[0][0] &&
            event.results[0][0].transcript
              ? event.results[0][0].transcript.trim()
              : "";
          if (transcript) {
            input.value = transcript;
            form.submit();
          }
        };

        recognition.onerror = function () {
          listening = false;
          btn.classList.remove("listening");
          input.placeholder = origPlaceholder;
        };

        recognition.onend = function () {
          listening = false;
          btn.classList.remove("listening");
          input.placeholder = origPlaceholder;
        };

        try {
          recognition.start();
        } catch (err) {
          listening = false;
          btn.classList.remove("listening");
          input.placeholder = origPlaceholder;
        }
      });
    });
  });
})();
