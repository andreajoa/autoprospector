const { Client, LocalAuth } = require("whatsapp-web.js");
const qrcode = require("qrcode-terminal");
const express = require("express");

const app = express();
app.use(express.json());

const PYTHON_WEBHOOK = process.env.WEBHOOK_URL || "http://localhost:8000/api/whatsapp/incoming";

let isReady = false;

const client = new Client({
  authStrategy: new LocalAuth({ dataPath: "./wa-session" }),
  puppeteer: {
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  },
});

client.on("qr", (qr) => {
  console.log("\n📱 Scan this QR code with WhatsApp:\n");
  qrcode.generate(qr, { small: true });
});

client.on("ready", () => {
  console.log("✅ WhatsApp client is ready!");
  isReady = true;
});

client.on("disconnected", (reason) => {
  console.log("❌ WhatsApp disconnected:", reason);
  isReady = false;
});

client.on("message", async (msg) => {
  if (msg.fromMe) return;

  console.log(`📨 Message from ${msg.from}: ${msg.body.slice(0, 100)}`);

  // Forward to Python backend
  try {
    const resp = await fetch(PYTHON_WEBHOOK, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        from: msg.from,
        body: msg.body,
        timestamp: msg.timestamp,
        type: msg.type,
      }),
    });
    if (!resp.ok) console.error("Webhook failed:", resp.status);
  } catch (err) {
    console.error("Webhook error:", err.message);
  }
});

// ── REST API ──────────────────────────────────────────────────

app.get("/status", (req, res) => {
  res.json({ ready: isReady });
});

app.post("/send", async (req, res) => {
  const { to, message } = req.body;

  if (!isReady) {
    return res.status(503).json({ ok: false, error: "WhatsApp not ready" });
  }

  try {
    const result = await client.sendMessage(to, message);
    res.json({ ok: true, id: result.id._serialized });
  } catch (err) {
    res.status(500).json({ ok: false, error: err.message });
  }
});

app.get("/qr", (req, res) => {
  if (isReady) {
    return res.json({ status: "ready", message: "Already connected" });
  }
  res.json({ status: "waiting", message: "Check terminal for QR code" });
});

// ── Start ─────────────────────────────────────────────────────

const PORT = process.env.PORT || 3001;
app.listen(PORT, () => {
  console.log(`🌐 WhatsApp bridge running on port ${PORT}`);
});

client.initialize();
