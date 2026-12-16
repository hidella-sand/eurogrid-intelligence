
from pathlib import Path

from dotenv import dotenv_values
from pymongo import MongoClient


PROJECT_ROOT = Path(__file__).resolve().parents[2]

ENV_FILE = (
    PROJECT_ROOT
    / "infrastructure"
    / "mongodb"
    / ".env"
)

HOST = "127.0.0.1"
PORT = 27017


def main():
    print("=" * 60)
    print("EUROGRID INTELLIGENCE - MONGODB SETUP")
    print("=" * 60)

    config = dotenv_values(ENV_FILE)

    required_keys = [
        "MONGO_ROOT_USERNAME",
        "MONGO_ROOT_PASSWORD",
        "MONGO_APP_USERNAME",
        "MONGO_APP_PASSWORD",
        "MONGO_DATABASE",
    ]

    missing_keys = [
        key for key in required_keys
        if not config.get(key)
    ]

    if missing_keys:
        raise RuntimeError(
            f"Missing configuration keys: {missing_keys}"
        )

    database_name = config["MONGO_DATABASE"]
    app_username = config["MONGO_APP_USERNAME"]

    print("\n===== ADMINISTRATOR CONNECTION =====")

    with MongoClient(
        host=HOST,
        port=PORT,
        username=config["MONGO_ROOT_USERNAME"],
        password=config["MONGO_ROOT_PASSWORD"],
        authSource="admin",
        serverSelectionTimeoutMS=5000,
    ) as admin_client:

        admin_client.admin.command("ping")

        print("Administrator authentication: PASSED")

        database = admin_client[database_name]

        expected_role = {
            "role": "readWrite",
            "db": database_name,
        }

        user_info = database.command(
            "usersInfo",
            app_username,
        )

        print("\n===== APPLICATION USER SETUP =====")

        if not user_info["users"]:
            database.command(
                "createUser",
                app_username,
                pwd=config["MONGO_APP_PASSWORD"],
                roles=[expected_role],
            )

            print("Application user created successfully.")

        else:
            print("Application user already exists.")

        user_info = database.command(
            "usersInfo",
            app_username,
        )

        actual_roles = user_info["users"][0]["roles"]

        if actual_roles != [expected_role]:
            raise RuntimeError(
                "Unexpected application user permissions."
            )

        print(f"Username: {app_username}")
        print(f"Database: {database_name}")
        print("Role: readWrite")
        print("Permission validation: PASSED")

    print("\n===== APPLICATION CONNECTION =====")

    with MongoClient(
        host=HOST,
        port=PORT,
        username=app_username,
        password=config["MONGO_APP_PASSWORD"],
        authSource=database_name,
        serverSelectionTimeoutMS=5000,
    ) as app_client:

        app_client.admin.command("ping")

        database = app_client[database_name]

        collections = database.list_collection_names()

        print("Application authentication: PASSED")
        print("Database access: PASSED")
        print(f"Existing collections: {collections}")

    print("\n" + "=" * 60)
    print("MONGODB SETUP COMPLETED SUCCESSFULLY")
    print("=" * 60)


if __name__ == "__main__":
    main()
