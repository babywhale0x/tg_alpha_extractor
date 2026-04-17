import sqlite3
import requests
import sys
import time
import os
import re
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
TARGET_USER_ID = os.getenv("TARGET_USER_ID")
try:
    MIN_SCORE = int(os.getenv("MIN_SCORE", "5"))
except ValueError:
    MIN_SCORE = 5

try:
    POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "900"))
except ValueError:
    POLL_INTERVAL = 900

ALLOWED_CHAT_IDS_STR = os.getenv("ALLOWED_CHAT_IDS", "")
ALLOWED_CHATS = [c.strip() for c in ALLOWED_CHAT_IDS_STR.split(",") if c.strip()]

# Keywords for deep alpha filter
KEYWORDS = [
    "buy", "sell", "invest", "whale", "kol", "smart traders", "alpha", "insider", 
    "cz", "vitalik", "justin sun", "funding", "launch", "airdrop", "partnership",
    "gem", "vc", "tokenomics", "presale", "usd", "limit order", "confirmation",
    "take profit", "stop loss", "tp", "sl", "long", "short"
]

def init_db():
    try:
        conn = sqlite3.connect("messages.db")
        cursor = conn.cursor()
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat TEXT,
            sender TEXT,
            text TEXT,
            date TEXT,
            processed INTEGER DEFAULT 0
        )
        """)
        try:
            cursor.execute("ALTER TABLE messages ADD COLUMN timestamp INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        try:
            cursor.execute("ALTER TABLE messages ADD COLUMN msg_id INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        conn.commit()
        return conn, cursor
    except sqlite3.Error as e:
        print(f"Database setup error: {e}")
        sys.exit(1)

def send_telegram_alert(text):
    if not BOT_TOKEN or not TARGET_USER_ID:
        print(" -> Warning: Telegram bot token or target ID not set. Skipping Telegram notification.")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": TARGET_USER_ID, "text": text, "parse_mode": "HTML"}
    try:
        r = requests.post(url, json=payload, timeout=10)
        if not r.ok:
            print(f" -> Error sending to Telegram: {r.text}")
        else:
            print(" -> Successfully pushed payload to Telegram!")
    except Exception as e:
        print(f" -> Error connecting to Telegram API: {e}")

def prompt_llm(prompt_text):
    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "gemma4:latest",
                "prompt": prompt_text,
                "stream": False
            },
            timeout=300
        )
        response.raise_for_status()
        resp_json = response.json()
        if "response" in resp_json:
            res = resp_json["response"].strip()
            if "[NO_INSIGHT]" in res or res == "NO_INSIGHT":
                return None
            return res
        else:
            return None
    except requests.exceptions.ConnectionError:
        print(" -> Error: Could not connect to Ollama. Is it running?")
        return None
    except requests.exceptions.Timeout:
        print(" -> Error: Ollama request timed out.")
        return None
    except Exception as e:
        print(f" -> Error communicating with Ollama: {e}")
        return None

def analyze_hot_chat(messages_text):
    joined = "\n\n".join(messages_text)
    prompt = f"""
You are my expert crypto AI assistant. 
The following is a fast-moving, active discussion from a single Telegram group (many messages in a short time).
Summarize the current topic of discussion. Speak in the first person directly to me (e.g., "I noticed that...", "You should look into...").
Identify any major sentiment, core arguments, or key announcements.
You must also give it a priority score from 1-10 based on how important this topic is.

Format EXACTLY like this:
Hot Topic Summary: [Your summary here, in first-person]
Sentiment: [Bullish/Bearish/Neutral/Confusion/Hype]
Score: [1-10]

Messages:
{joined}
"""
    return prompt_llm(prompt)

def analyze_alpha_message(text):
    prompt = f"""
You are my personal AI assistant extracting HIGH-VALUE insights from Telegram chats.

Evaluate the message below.
If it is arbitrary shilling, sticker spam, casual greetings, user commands, or low-effort hype, YOU MUST RETURN EXACTLY: [NO_INSIGHT]
ONLY extract an insight if it contains structural updates, funding, technical discussions, valuable market alpha, or major announcements.

You MUST score the insight from 1 to 10 based on relevance and actionability.
A score of 10 means immediate high-value action is required. A score of 1 means it's interesting but irrelevant.

You MUST also categorize this insight using exactly one of these tags: [ALPHA, NEWS, SIGNALS, SPAM]

Crucially, your "Insight", "Why it matters", and "Action" fields MUST be written in the first person directly to me (e.g., "I noticed a trading signal...", "You should consider doing this...").

Format EXACTLY like this:
Tag: [ALPHA/NEWS/SIGNALS/SPAM]
Insight: [The core alpha, in first-person]
Why it matters: [Why it is important, in first-person]
Action: [What you recommend I should do, in first-person]
Score: [1-10]

Message:
{text}
"""
    return prompt_llm(prompt)

def analyze_whitelisted_batch(messages_text):
    joined = "\n".join(messages_text)
    prompt = f"""
You are my personal AI assistant.
I am handing you a batch of unread messages from a priority whitelisted Telegram group.
Your task is to give me a summary of what I missed.
If the messages span multiple hours, provide an hourly breakdown. However, if the conversation over several hours is centered around the same topic, you can batch it together and give a full synthesized report.
Crucially, you MUST speak in the first person directly to me (e.g., "I noticed that...", "Here is what happened...", "You should look into...", "These are actions you could take").
Make it actionable, pointing out trading signals, major Alpha, or specific decisions I should consider.

Messages:
{joined}
"""
    return prompt_llm(prompt)

def is_valuable_pre_filter(text):
    text_lower = text.lower()
    if any(k in text_lower for k in KEYWORDS):
        return True
    sentence_count = len([s for s in text.replace('!', '.').replace('?', '.').split('.') if s.strip()])
    if sentence_count > 2:
        return True
    return False

def extract_score(text):
    match = re.search(r'Score:\s*(\d+)', text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return 10 # Default to max score if LLM fails format so we don't accidentally drop it

def extract_tag(text):
    match = re.search(r'Tag:\s*(ALPHA|NEWS|SIGNALS|SPAM)', text, re.IGNORECASE)
    if match:
        return match.group(1).upper()
    return "ALPHA"

def process_batch():
    conn, cursor = init_db()
    try:
        cursor.execute("SELECT id, chat, sender, text, timestamp FROM messages WHERE processed = 0 ORDER BY timestamp ASC")
        rows = cursor.fetchall()
        
        if not rows:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] No new messages to process.")
            return

        print(f"[{datetime.now().strftime('%H:%M:%S')}] Found {len(rows)} unprocessed messages. Processing...")

        chat_groups = {}
        for row in rows:
            chat_id = row[1]
            if chat_id not in chat_groups:
                chat_groups[chat_id] = []
            chat_groups[chat_id].append(row)

        processed_ids = []

        for chat, msgs in chat_groups.items():
            if not msgs:
                continue

            if chat in ALLOWED_CHATS:
                oldest_ts = msgs[0][4]
                if (time.time() - oldest_ts) < 3600 and len(msgs) < 100:
                    continue  # Keep accumulating for the hourly summary
                    
                print(f"[{datetime.now().strftime('%H:%M:%S')}] [Chat ID: {chat}] Generating whitelisted hourly summary...")
                formatted_msgs = []
                for m in msgs:
                    msg_id, _, sender, text, ts = m
                    dt_str = datetime.fromtimestamp(ts).strftime('%m-%d %H:%M')
                    formatted_msgs.append(f"[{dt_str}] Sender {sender}: {text}")
                
                result = analyze_whitelisted_batch(formatted_msgs)
                processed_ids.extend([m[0] for m in msgs])
                
                if result:
                    print(f"\n--- WHITELISTED SUMMARY ---\n" + result)
                    send_telegram_alert(f"🌟 <b>WHITELISTED SUMMARY</b> [Chat: {chat}]\n\n{result}")
                continue # Skip normal filters for whitelisted chats

            newest_ts = msgs[-1][4]
            recent_msgs = [m for m in msgs if m[4] > 0 and (newest_ts - m[4]) <= 300]
            
            if len(recent_msgs) >= 20:
                print(f"[Chat ID: {chat}] HOT GROUP DETECTED! Summarizing...")
                texts = [m[3] for m in recent_msgs if m[3] and len(m[3].strip()) > 5]
                if texts:
                    result = analyze_hot_chat(texts)
                    if result:
                        score = extract_score(result)
                        print(f" -> Scored: {score}/10")
                        if score >= MIN_SCORE:
                            print("\n--- HOT CHAT SUMMARY ---\n" + result)
                            send_telegram_alert(f"🔥 <b>HOT CHAT DETECTED</b> [Chat: {chat}]\n\n{result}")
                        else:
                            print(f" -> Demoted: Score ({score}) below minimum threshold ({MIN_SCORE}).")
                
                processed_ids.extend([m[0] for m in recent_msgs])
                older_msgs = [m for m in msgs if m not in recent_msgs]
                msgs = older_msgs 

            for m in msgs:
                msg_id, _, _, text, _ = m
                processed_ids.append(msg_id)
                
                if not text or len(text.strip()) < 10:
                    continue
                    
                if is_valuable_pre_filter(text):
                    print(f"Analyzing potential alpha...")
                    result = analyze_alpha_message(text)
                    if result:
                        score = extract_score(result)
                        tag = extract_tag(result)
                        print(f" -> Scored: {score}/10 | Tag: {tag}")
                        
                        if tag == "SPAM":
                            print(" -> Dropped: Tagged as SPAM by LLM.")
                        elif score >= MIN_SCORE:
                            print(f"\n--- NEW {tag} INSIGHT ---\n" + result)
                            emoji = "🚀" if tag == "ALPHA" else "📰" if tag == "NEWS" else "⚡️" if tag == "SIGNALS" else "🔔"
                            send_telegram_alert(f"{emoji} <b>[{tag}] ALERT</b> [Chat: {chat}]\n\n{result}")
                        else:
                            print(f" -> Demoted: Score ({score}) below minimum threshold ({MIN_SCORE}).")
                    else:
                        print(" -> Dropped: [NO_INSIGHT] spam/shill.")

        if processed_ids:
            for i in range(0, len(processed_ids), 100):
                batch = processed_ids[i:i+100]
                placeholders = ','.join(['?']*len(batch))
                cursor.execute(f"UPDATE messages SET processed = 1 WHERE id IN ({placeholders})", batch)
            conn.commit()
            print(f" -> {len(processed_ids)} records successfully marked as processed in DB.")

    except sqlite3.Error as e:
        print(f"Database execution error: {e}")
    except Exception as e:
        print(f"Process error: {e}")
    finally:
        if conn:
            conn.close()

def main():
    print("--------------------------------------------------")
    print(f"🚀 Telegram AI Worker Started")
    print(f"⚙️  Poll Interval: {POLL_INTERVAL} seconds ({POLL_INTERVAL/60:.1f} mins)")
    print(f"🎯 Default Minimum Score Threshold: {MIN_SCORE}/10")
    print("--------------------------------------------------")
    
    while True:
        process_batch()
        print(f"Sleeping for {POLL_INTERVAL/60:.1f} minutes...")
        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopping AI Worker...")