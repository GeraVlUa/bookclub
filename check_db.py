import asyncio
from sqlalchemy import create_engine, text

async def main():
    engine = create_engine('postgresql+asyncpg://application:password@localhost:5432/application')
    conn = engine.connect()
    # Check if table exists
    result = conn.execute(text(
        "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name='chat_installations'"
    ))
    print("Tables found:", result.fetchall())
    
    # Try to select from chat_installations
    try:
        result = conn.execute(text('SELECT * FROM chat_installations'))
        rows = result.fetchall()
        print("Chat installations:", rows)
    except Exception as e:
        print("Error selecting from chat_installations:", e)
    
    conn.close()
    
asyncio.run(main())
