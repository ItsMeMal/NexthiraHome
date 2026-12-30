import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import makeWASocket, { Browsers, downloadMediaMessage, useMultiFileAuthState } from "@whiskeysockets/baileys";
import QRCode from "qrcode";
import pino from "pino";

process.umask(0o077);

const MAX_MEDIA_BYTES = 8 * 1024 * 1024;
const logger = pino({ level: "silent" });

const authDir = path.resolve(process.argv[2] || "./auth");
fs.mkdirSync(authDir, { recursive: true, mode: 0o700 });

function emit(event) {
  try {
    process.stdout.write(JSON.stringify(event) + "\n");
  } catch (_) {}
}

let socket = null;
let stopped = false;
let reconnectTimer = null;
let reconnectDelay = 2500;

async function connect() {
  if (stopped) return;
  try {
    const { state, saveCreds } = await useMultiFileAuthState(authDir);
    socket = makeWASocket({
      auth: state,
      logger,
      browser: Browsers.ubuntu("Chrome"),
      printQRInTerminal: false,
      markOnlineOnConnect: false,
      syncFullHistory: false,
      shouldSyncHistoryMessage: () => false
    });

    socket.ev.on("creds.update", saveCreds);
    socket.ev.on("connection.update", async update => {
      if (update.qr) {
        try {
          const data = await QRCode.toDataURL(update.qr, { width: 300, margin: 1, errorCorrectionLevel: "M" });
          emit({ event: "qr", data });
        } catch (error) {
          emit({ event: "error", message: "Could not render WhatsApp pairing QR: " + String(error.message || error).slice(0, 160) });
        }
      }
      if (update.connection === "open") {
        reconnectDelay = 2500;
        emit({ event: "status", status: "connected" });
      }
      if (update.connection === "close") {
        const code = update.lastDisconnect?.error?.output?.statusCode || 0;
        socket = null;
        if (stopped) return;
        if (code === 401) {
          emit({ event: "status", status: "logged_out" });
          try { fs.rmSync(authDir, { recursive: true, force: true }); } catch (_) {}
          fs.mkdirSync(authDir, { recursive: true, mode: 0o700 });
          reconnectDelay = 2500;
        } else {
          emit({ event: "status", status: "reconnecting" });
          emit({ event: "error", message: "WhatsApp connection closed (code " + String(code) + "). Reconnecting." });
          reconnectDelay = Math.min(Math.max(reconnectDelay * 1.7, 2500), 30000);
        }
        if (!reconnectTimer) {
          reconnectTimer = setTimeout(() => {
            reconnectTimer = null;
            connect().catch(error => emit({ event: "error", message: String(error.message || error).slice(0, 220) }));
          }, reconnectDelay);
        }
      }
    });

    socket.ev.on("messages.upsert", async event => {
      if (event.type !== "notify") return;
      for (const message of event.messages || []) {
        if (!message || message.key?.fromMe) continue;
        const jid = String(message.key?.remoteJid || "");
        if (!jid || jid === "status@broadcast" || jid.endsWith("@g.us") || jid.endsWith("@broadcast")) continue;
        const original = message.message || {};
        const body = original.ephemeralMessage?.message
          || original.viewOnceMessage?.message
          || original.viewOnceMessageV2?.message
          || original;
        const text = body.conversation
          || body.extendedTextMessage?.text
          || body.imageMessage?.caption
          || body.documentMessage?.caption
          || "";
        const image = body.imageMessage;
        const document = body.documentMessage;
        const media = image || document;
        let attachment = null;
        let attachment_error = "";
        if (media) {
          const mime = String(media.mimetype || (image ? "image/jpeg" : "")).split(";")[0].toLowerCase();
          const extension = mime === "image/png" ? "png" : mime === "image/webp" ? "webp" : "jpg";
          const name = image
            ? "whatsapp-image." + extension
            : String(document.fileName || "whatsapp-document.txt").replace(/[\\/]/g, "_").slice(0, 180);
          const advertisedSize = Number(media.fileLength || 0);
          if (advertisedSize > MAX_MEDIA_BYTES) {
            attachment_error = "Attachments are limited to 8 MB each.";
          } else {
            try {
              const stream = await downloadMediaMessage(
                message,
                "stream",
                {},
                { logger, reuploadRequest: socket.updateMediaMessage }
              );
              const chunks = [];
              let totalBytes = 0;
              for await (const chunk of stream) {
                const bufferChunk = Buffer.from(chunk);
                totalBytes += bufferChunk.length;
                if (totalBytes > MAX_MEDIA_BYTES) {
                  stream.destroy();
                  throw new Error("The WhatsApp attachment exceeds 8 MB.");
                }
                chunks.push(bufferChunk);
              }
              if (!totalBytes) throw new Error("The WhatsApp attachment is empty.");
              attachment = { name, data: Buffer.concat(chunks, totalBytes).toString("base64") };
            } catch (_) {
              attachment_error = "Could not download the WhatsApp attachment.";
            }
          }
        }
        if ((!text || typeof text !== "string" || !text.trim()) && !attachment && !attachment_error) continue;
        emit({
          event: "message",
          chat_id: jid,
          name: String(message.pushName || jid.split("@")[0]).slice(0, 100),
          text: typeof text === "string" ? text.slice(0, 12000) : "",
          attachment,
          attachment_error
        });
      }
    });
  } catch (error) {
    emit({ event: "error", message: String(error.message || error).slice(0, 220) });
    emit({ event: "status", status: "error" });
    if (!stopped && !reconnectTimer) {
      reconnectTimer = setTimeout(() => {
        reconnectTimer = null;
        connect().catch(err => emit({ event: "error", message: String(err.message || err).slice(0, 220) }));
      }, reconnectDelay);
    }
  }
}

const input = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
input.on("line", async line => {
  let command;
  try { command = JSON.parse(line); } catch (_) { return; }
  if (!command || typeof command !== "object") return;
  if (command.op === "send") {
    const jid = String(command.jid || "");
    const text = String(command.text || "");
    if (!socket || !jid || !text || text.length > 4000) return;
    try {
      await socket.sendMessage(jid, { text });
    } catch (error) {
      emit({ event: "error", message: "WhatsApp send failed: " + String(error.message || error).slice(0, 180) });
    }
  } else if (command.op === "disconnect") {
    stopped = true;
    if (reconnectTimer) clearTimeout(reconnectTimer);
    try { socket?.end(undefined); } catch (_) {}
    emit({ event: "status", status: "stopped" });
    setTimeout(() => process.exit(0), 250);
  } else if (command.op === "logout") {
    stopped = true;
    if (reconnectTimer) clearTimeout(reconnectTimer);
    try { await socket?.logout(); } catch (_) {}
    try { fs.rmSync(authDir, { recursive: true, force: true }); } catch (_) {}
    emit({ event: "status", status: "logged_out" });
    setTimeout(() => process.exit(0), 250);
  }
});

emit({ event: "status", status: "starting" });
connect().catch(error => emit({ event: "error", message: String(error.message || error).slice(0, 220) }));
