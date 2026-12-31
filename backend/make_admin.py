
from database import SessionLocal
import models

db = SessionLocal()

try:
    user = db.query(models.User).filter(
        models.User.email == "abhi@test.com"
    ).first()

    if user:
        user.role = "admin"
        db.commit()
        print("Success! Your account is now an admin.")
    else:
        print("User not found. Check your registered email.")

finally:
    db.close()
