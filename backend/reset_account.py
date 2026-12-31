
from getpass import getpass

from database import SessionLocal
from models import User
from auth import hash_password

db = SessionLocal()

try:
    users = db.query(User).order_by(User.id).all()

    if not users:
        print("No registered accounts found.")
    else:
        print("\n=== DISASTERAI REGISTERED ACCOUNTS ===")

        for index, user in enumerate(users, start=1):
            print(f"{index}. Email: {user.email} | Name: {user.full_name}")

        choice = int(input("\nEnter the account number to recover: "))

        if choice < 1 or choice > len(users):
            print("Invalid account number.")
        else:
            user = users[choice - 1]

            print("\nSelected account:", user.email)

            new_password = getpass("Enter your new password: ")

            if len(new_password.encode("utf-8")) < 8:
                print("Password must contain at least 8 bytes.")
            elif len(new_password.encode("utf-8")) > 72:
                print("Password must not exceed 72 bytes.")
            else:
                user.hashed_password = hash_password(new_password)
                db.commit()

                print("\nPassword reset successful!")
                print("Your registered email is:", user.email)
                print("You can now log in to DisasterAI.")

finally:
    db.close()
