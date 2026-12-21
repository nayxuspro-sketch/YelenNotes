/* Enregistrement facultatif d'un message local et assemblage audio entièrement côté navigateur. */
(function () {
    "use strict";

    var form = document.getElementById("bulletin-audio-form");
    var startButton = document.getElementById("bulletin-record-start");
    if (!form || !startButton) return;

    var stopButton = document.getElementById("bulletin-record-stop");
    var fileInput = document.getElementById("bulletin-voice-file");
    var clearButton = document.getElementById("bulletin-voice-clear");
    var preview = document.getElementById("bulletin-voice-preview");
    var status = document.getElementById("bulletin-voice-status");
    var submitButton = document.getElementById("bulletin-audio-submit");
    var submitLabel = document.getElementById("bulletin-audio-submit-label");
    var defaultSubmitLabel = submitLabel.textContent;
    var maxDurationSeconds = 30;
    var maxFileBytes = 10 * 1024 * 1024;
    var voiceBlob = null;
    var voiceUrl = null;
    var recorder = null;
    var recorderStream = null;
    var recordedChunks = [];
    var discardCurrentRecording = false;
    var recordingTimer = null;

    function setStatus(message, isError) {
        status.textContent = message;
        status.classList.toggle("text-danger", Boolean(isError));
        status.classList.toggle("text-muted", !isError);
    }

    function stopTracks() {
        if (recorderStream) {
            recorderStream.getTracks().forEach(function (track) { track.stop(); });
            recorderStream = null;
        }
    }

    function clearVoice() {
        if (recorder && recorder.state !== "inactive") {
            discardCurrentRecording = true;
            recorder.stop();
        }
        stopTracks();
        if (recordingTimer) window.clearTimeout(recordingTimer);
        recordingTimer = null;
        voiceBlob = null;
        fileInput.value = "";
        preview.pause();
        preview.removeAttribute("src");
        preview.hidden = true;
        clearButton.hidden = true;
        submitLabel.textContent = defaultSubmitLabel;
        if (voiceUrl) window.URL.revokeObjectURL(voiceUrl);
        voiceUrl = null;
        setStatus("Aucun message local sélectionné. Le résumé français seul pourra être téléchargé.", false);
    }

    function setVoice(blob, sourceLabel) {
        if (!blob || !blob.size || blob.size > maxFileBytes) {
            clearVoice();
            setStatus("Le fichier audio est vide ou dépasse la limite de 10 Mio.", true);
            return;
        }
        voiceBlob = blob;
        if (voiceUrl) window.URL.revokeObjectURL(voiceUrl);
        voiceUrl = window.URL.createObjectURL(blob);
        preview.src = voiceUrl;
        preview.hidden = false;
        clearButton.hidden = false;
        submitLabel.textContent = "Générer le WAV combiné";
        setStatus(sourceLabel + " prêt. Il restera dans ce navigateur et ne sera pas envoyé au serveur.", false);
    }

    startButton.addEventListener("click", async function () {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
            setStatus("L’enregistrement direct n’est pas disponible ici. Choisissez un fichier enregistré sur cet appareil.", true);
            return;
        }
        if (!window.isSecureContext) {
            setStatus("Le navigateur bloque l’accès au micro sur cette adresse. Sur le réseau de l’école, choisissez un fichier enregistré sur cet appareil.", true);
            return;
        }
        try {
            recorderStream = await navigator.mediaDevices.getUserMedia({ audio: true });
            var mimeType = "";
            ["audio/webm;codecs=opus", "audio/ogg;codecs=opus"].some(function (candidate) {
                if (typeof window.MediaRecorder.isTypeSupported === "function" && window.MediaRecorder.isTypeSupported(candidate)) {
                    mimeType = candidate;
                    return true;
                }
                return false;
            });
            recorder = mimeType ? new MediaRecorder(recorderStream, { mimeType: mimeType }) : new MediaRecorder(recorderStream);
            recordedChunks = [];
            recorder.ondataavailable = function (event) {
                if (event.data && event.data.size) recordedChunks.push(event.data);
            };
            recorder.onerror = function () {
                discardCurrentRecording = false;
                stopTracks();
                startButton.disabled = false;
                stopButton.disabled = true;
                setStatus("L’enregistrement du message a échoué.", true);
            };
            recorder.onstop = function () {
                stopTracks();
                startButton.disabled = false;
                stopButton.disabled = true;
                if (recordingTimer) window.clearTimeout(recordingTimer);
                recordingTimer = null;
                var shouldDiscard = discardCurrentRecording;
                discardCurrentRecording = false;
                if (!shouldDiscard) {
                    var recorded = new Blob(recordedChunks, { type: recorder.mimeType || "audio/webm" });
                    setVoice(recorded, "Enregistrement vocal");
                }
            };
            recorder.start(250);
            startButton.disabled = true;
            stopButton.disabled = false;
            setStatus("Enregistrement en cours… parlez naturellement. La durée maximale est de 30 secondes.", false);
            recordingTimer = window.setTimeout(function () {
                if (recorder && recorder.state !== "inactive") recorder.stop();
            }, maxDurationSeconds * 1000);
        } catch (error) {
            stopTracks();
            startButton.disabled = false;
            stopButton.disabled = true;
            setStatus("Microphone non autorisé ou indisponible. Vous pouvez sélectionner un fichier audio enregistré.", true);
        }
    });

    stopButton.addEventListener("click", function () {
        if (recorder && recorder.state !== "inactive") recorder.stop();
    });

    fileInput.addEventListener("change", function () {
        var file = fileInput.files && fileInput.files[0];
        if (!file) return;
        if (file.size > maxFileBytes) {
            clearVoice();
            setStatus("Choisissez un fichier audio de 10 Mio maximum.", true);
            return;
        }
        if (!file.type.startsWith("audio/") && !/\.(wav|mp3|ogg|webm|m4a|aac)$/i.test(file.name)) {
            clearVoice();
            setStatus("Choisissez un fichier audio WAV, MP3, OGG, WebM, M4A ou AAC.", true);
            return;
        }
        setVoice(file, "Message audio sélectionné");
    });

    clearButton.addEventListener("click", clearVoice);

    function inspectVoiceDuration(blob) {
        return new Promise(function (resolve, reject) {
            var url = window.URL.createObjectURL(blob);
            var audio = new Audio();
            var timeout = window.setTimeout(function () {
                cleanup();
                reject(new Error("Le navigateur n’a pas pu lire la durée du fichier audio."));
            }, 10000);
            function cleanup() {
                window.clearTimeout(timeout);
                audio.removeAttribute("src");
                audio.load();
                window.URL.revokeObjectURL(url);
            }
            audio.addEventListener("loadedmetadata", function () {
                var duration = audio.duration;
                cleanup();
                resolve(duration);
            }, { once: true });
            audio.addEventListener("error", function () {
                cleanup();
                reject(new Error("Ce navigateur ne peut pas lire ce format audio. Essayez un WAV, MP3, OGG ou WebM."));
            }, { once: true });
            audio.preload = "metadata";
            audio.src = url;
        });
    }

    function decodeAudio(context, blob) {
        return blob.arrayBuffer().then(function (arrayBuffer) {
            return context.decodeAudioData(arrayBuffer);
        });
    }

    function encodeMonoPcmWav(audioBuffer) {
        var samples = audioBuffer.getChannelData(0);
        var dataBytes = samples.length * 2;
        var arrayBuffer = new ArrayBuffer(44 + dataBytes);
        var view = new DataView(arrayBuffer);
        function writeText(offset, text) {
            for (var i = 0; i < text.length; i += 1) view.setUint8(offset + i, text.charCodeAt(i));
        }
        writeText(0, "RIFF");
        view.setUint32(4, 36 + dataBytes, true);
        writeText(8, "WAVE");
        writeText(12, "fmt ");
        view.setUint32(16, 16, true);
        view.setUint16(20, 1, true);
        view.setUint16(22, 1, true);
        view.setUint32(24, audioBuffer.sampleRate, true);
        view.setUint32(28, audioBuffer.sampleRate * 2, true);
        view.setUint16(32, 2, true);
        view.setUint16(34, 16, true);
        writeText(36, "data");
        view.setUint32(40, dataBytes, true);
        for (var j = 0; j < samples.length; j += 1) {
            var sample = Math.max(-1, Math.min(1, samples[j]));
            view.setInt16(44 + j * 2, sample < 0 ? sample * 32768 : sample * 32767, true);
        }
        return new Blob([arrayBuffer], { type: "audio/wav" });
    }

    async function combineAudio(summaryBlob, localVoiceBlob) {
        var AudioContextClass = window.AudioContext || window.webkitAudioContext;
        var OfflineAudioContextClass = window.OfflineAudioContext || window.webkitOfflineAudioContext;
        if (!AudioContextClass || !OfflineAudioContextClass) {
            throw new Error("Ce navigateur ne peut pas assembler les deux pistes audio. Télécharge le résumé français seul ou utilise un navigateur récent.");
        }
        var durationBeforeDecode = await inspectVoiceDuration(localVoiceBlob);
        if (!Number.isFinite(durationBeforeDecode) || durationBeforeDecode <= 0 || durationBeforeDecode > maxDurationSeconds) {
            throw new Error("Le message local doit durer entre 1 et 30 secondes.");
        }
        var context = new AudioContextClass();
        try {
            var decoded = await Promise.all([
                decodeAudio(context, summaryBlob),
                decodeAudio(context, localVoiceBlob)
            ]);
            var summary = decoded[0];
            var localVoice = decoded[1];
            var sampleRate = 44100;
            var silenceSeconds = 0.45;
            var duration = summary.duration + silenceSeconds + localVoice.duration;
            if (!Number.isFinite(duration) || duration > 90) {
                throw new Error("La durée totale du bulletin audio dépasse la limite autorisée.");
            }
            var offline = new OfflineAudioContextClass(1, Math.ceil(duration * sampleRate), sampleRate);
            var summarySource = offline.createBufferSource();
            summarySource.buffer = summary;
            summarySource.connect(offline.destination);
            summarySource.start(0);
            var voiceSource = offline.createBufferSource();
            voiceSource.buffer = localVoice;
            voiceSource.connect(offline.destination);
            voiceSource.start(summary.duration + silenceSeconds);
            var rendered = await offline.startRendering();
            return encodeMonoPcmWav(rendered);
        } finally {
            if (context.close) await context.close();
        }
    }

    form.addEventListener("submit", async function (event) {
        if (!voiceBlob) return;
        event.preventDefault();
        submitButton.disabled = true;
        setStatus("Génération du résumé français et assemblage du message local…", false);
        try {
            var response = await fetch(form.action, {
                method: "POST",
                body: new FormData(form),
                credentials: "same-origin",
                headers: { "X-Requested-With": "XMLHttpRequest" }
            });
            var contentType = response.headers.get("Content-Type") || "";
            if (!response.ok || !contentType.toLowerCase().includes("audio/wav")) {
                if (response.url && response.url !== window.location.href) {
                    window.location.assign(response.url);
                    return;
                }
                throw new Error("Le résumé français n’a pas pu être généré. Vérifie la voix Windows installée puis réessaie.");
            }
            var combined = await combineAudio(await response.blob(), voiceBlob);
            var downloadUrl = window.URL.createObjectURL(combined);
            var link = document.createElement("a");
            var scope = (form.elements.scope.value || "periode").toLowerCase();
            link.href = downloadUrl;
            link.download = "ovicloud_bulletin_vocal_" + scope + "_message_local.wav";
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.setTimeout(function () { window.URL.revokeObjectURL(downloadUrl); }, 30000);
            setStatus("WAV combiné téléchargé. Le message parlé a été traité dans ce navigateur; il n’est pas archivé.", false);
        } catch (error) {
            setStatus(error && error.message ? error.message : "L’assemblage audio a échoué. Essaie un fichier WAV ou un enregistrement plus court.", true);
        } finally {
            submitButton.disabled = false;
        }
    });

    window.addEventListener("pagehide", function () {
        if (recordingTimer) window.clearTimeout(recordingTimer);
        stopTracks();
        if (voiceUrl) window.URL.revokeObjectURL(voiceUrl);
    });
}());
