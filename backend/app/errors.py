"""Turn common setup failures into short, safe messages for the UI."""


def explain(exc):
    """Short, safe explanation of common setup errors (no stack trace or SQL is sent to the client)."""
    name, text = type(exc).__name__, str(exc)
    if 'OperationalError' in name or 'Connection refused' in text or "Can't connect" in text:
        if '1045' in text or 'Access denied' in text:
            return 'Database login failed: check MYSQL_USER / MYSQL_PASSWORD in backend/.env'
        if '1049' in text or 'Unknown database' in text:
            return 'Database ewastetrace not found: run database/01_schema.sql and 02_seed_data.sql'
        if 'no such table' in text:
            return 'Offline database is empty: run python scripts/init_offline.py'
        return 'Cannot connect to MySQL: is the MySQL server running? (or set DB_BACKEND=sqlite for offline mode)'
    if 'ProgrammingError' in name and ('1146' in text or "doesn't exist" in text):
        return 'Tables missing: run database/01_schema.sql and 02_seed_data.sql'
    if 'ServerSelectionTimeout' in name:
        return 'Cannot connect to MongoDB: is mongod running? (or set DOC_BACKEND=file for offline mode)'
    if isinstance(exc, ModuleNotFoundError):
        return f'Missing Python package: {exc.name}. Run pip install -r requirements.txt'
    return 'Internal server error (see the uvicorn terminal for details)'
