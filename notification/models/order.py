from service.db import BaseModel
from peewee import PrimaryKeyField, CharField, UUIDField, IntegerField, DateTimeField, BooleanField

class Order(BaseModel):
    class Meta:
        db_table = "Orders"

    uuid = UUIDField(primary_key=True)
    fullName = CharField()
    phoneNumber = CharField()
    delivery = IntegerField()
    deliveryMessage = CharField(null=True)
    promoCodeUUID = UUIDField(null=True)
    status = IntegerField(null=True)
    createdAt = DateTimeField(null=True)
    updatedAt = DateTimeField(null=True)
    deletedAt = DateTimeField(null=True)
    paymentTypeId = IntegerField(null=True)
    email = CharField(null=True)
    payerTypeId = IntegerField(null=True)
    comment = CharField(null=True)
    isNotified = BooleanField(null=True)
