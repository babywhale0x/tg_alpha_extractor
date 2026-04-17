import os
import sys
import time
import asyncio
import sqlite3
import warnings
from telethon import TelegramClient, events
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Windows specific fix for asyncio and Telethon
if sys.platform == 'win32':
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=DeprecationWarning)
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Fetch API credentials
API_ID_STR = os.getenv("TELEGRAM_API_ID")
API_HASH = os.getenv("TELEGRAM_API_HASH")
ALLOWED_CHAT_IDS_STR = os.getenv("ALLOWED_CHAT_IDS", "")

if not API_ID_STR or not API_HASH:
    print("Error: TELEGRAM_API_ID or TELEGRAM_API_HASH is missing in .env")
    sys.exit(1)

try:
    API_ID = int(API_ID_STR)
except ValueError:
    print("Error: TELEGRAM_API_ID must be an integer.")
    sys.exit(1)

# Parse whitelist
ALLOWED_CHATS = []
if ALLOWED_CHAT_IDS_STR and ALLOWED_CHAT_IDS_STR.strip():
    ALLOWED_CHATS = [c.strip() for c in ALLOWED_CHAT_IDS_STR.split(",") if c.strip()]

# Initialize Telegram connection
client = TelegramClient("session", API_ID, API_HASH)

# Setup SQLite Database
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
        print(f"Database error during initialization: {e}")
        sys.exit(1)

conn, cursor = init_db()

async def catch_up_offline_messages():
    if not ALLOWED_CHATS:
        print("No whitelist configured. Offline catch-up skipped (requires specific chat IDs).")
        return

    print(f"Starting Offline Catch-up for {len(ALLOWED_CHATS)} whitelisted chats...")
    print(f"Fetching up to 200 missed messages per chat...")
    
    for chat_id_str in ALLOWED_CHATS:
        try:
            target_entity = int(chat_id_str)
            
            # Fetch last 200 messages
            messages = await client.get_messages(target_entity, limit=200)
            
            added_count = 0
            
            # Process from oldest to newest in that 200-message window
            for msg in reversed(messages):
                text = msg.message
                if not text:
                    continue
                    
                # Skip commands
                if text.startswith('/') or text.startswith('!'):
                    continue
                
                # Skip bot messages securely
                sender = msg.sender
                if sender and getattr(sender, 'bot', False):
                    continue
                
                msg_id = getattr(msg, 'id', 0)
                
                # Check if we already have this exact message ID in the database
                cursor.execute("SELECT 1 FROM messages WHERE chat = ? AND msg_id = ?", (chat_id_str, msg_id))
                if cursor.fetchone():
                    continue # Already processed this message
                
                current_timestamp = int(msg.date.timestamp()) if msg.date else int(time.time())
                
                try:
                    cursor.execute(
                        "INSERT INTO messages (chat, sender, text, date, timestamp, msg_id) VALUES (?, ?, ?, ?, ?, ?)",
                        (chat_id_str, str(msg.sender_id), text, str(msg.date), current_timestamp, msg_id)
                    )
                    added_count += 1
                except sqlite3.Error:
                    pass
            
            if added_count > 0:
                conn.commit()
                print(f"[Chat ID: {chat_id_str}] Successfully backfilled {added_count} missed messages!")
            else:
                print(f"[Chat ID: {chat_id_str}] Up to date. No missed messages.")
                
        except ValueError:
            print(f"[Chat ID: {chat_id_str}] Invalid ID format. Must be a number.")
        except Exception as e:
            print(f"[Chat ID: {chat_id_str}] Could not run catch-up: {e}")

@client.on(events.NewMessage)
async def handler(event):
    text = event.message.message

    if not text:
        return
        
    # Skip command messages
    if text.startswith('/') or text.startswith('!'):
        return

    chat_id_str = str(event.chat_id)

    if ALLOWED_CHATS and chat_id_str not in ALLOWED_CHATS:
        return

    # Skip bot messages
    try:
        sender = await event.get_sender()
        if sender and getattr(sender, 'bot', False):
            return
    except Exception:
        pass

    msg_id = getattr(event.message, 'id', 0)
    
    # Check for duplicates before inserting
    cursor.execute("SELECT 1 FROM messages WHERE chat = ? AND msg_id = ?", (chat_id_str, msg_id))
    if cursor.fetchone():
        return

    try:
        chat = await event.get_chat()
        chat_name = getattr(chat, 'title', chat_id_str) if chat else chat_id_str
    except Exception:
        chat_name = chat_id_str

    current_timestamp = int(time.time())

    try:
        cursor.execute(
            "INSERT INTO messages (chat, sender, text, date, timestamp, msg_id) VALUES (?, ?, ?, ?, ?, ?)",
            (chat_id_str, str(event.sender_id), text, str(event.message.date), current_timestamp, msg_id)
        )
        conn.commit()
        
        # Safe printing for Windows
        preview = text[:60].replace('\n', ' ')
        print(f"[Chat: {chat_name} | ID: {chat_id_str}] Saved: {preview.encode('ascii', 'ignore').decode('ascii')}...")
        
    except sqlite3.Error as e:
        print(f"Database error while saving message: {e}")

async def main():
    print("Connecting to Telegram...")
    await client.start()
    
    # Run the offline catch-up feature directly on startup
    await catch_up_offline_messages()
    
    print("\n--------------------------------------------------")
    if ALLOWED_CHATS:
        print(f"Whitelisting active! Only reading from: {', '.join(ALLOWED_CHATS)}")
    else:
        print("No whitelist configured. Listening to ALL incoming chats.")
        
    print("Listening for new Telegram messages. Press Ctrl+C to stop.")
    print("--------------------------------------------------\n")
    await client.run_until_disconnected()

if __name__ == "__main__":
    try:
        client.loop.run_until_complete(main())
    except KeyboardInterrupt:
        print("\nStopping listener...")
    finally:
        if conn:
            conn.close()
            print("Database connection closed.")
        print("Done.")
