from app import app, db

with app.app_context():
    inspector = db.inspect(db.engine)
    tables = inspector.get_table_names()
    print("Tables:", tables)

    for table_name in tables:
        columns = inspector.get_columns(table_name)
        print(f"Table '{table_name}' columns:", [c['name'] for c in columns])