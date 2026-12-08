
from database import init_database, get_latest_data

try:
    print("Dang ket noi Neon PostgreSQL...")

    init_database()

    print("KET NOI NEON THANH CONG!")
    print("Du lieu moi nhat:", get_latest_data())

except Exception as error:
    print("KET NOI THAT BAI!")
    print("Chi tiet loi:", error)
