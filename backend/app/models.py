from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text, Boolean, UniqueConstraint, ForeignKeyConstraint
from sqlalchemy.orm import relationship
from app.database import Base

class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String, nullable=False)
    slug = Column(String, unique=True, index=True, nullable=False)
    status = Column(String, default="active", nullable=False) # active, suspended, deleted
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    customers = relationship("Customer", back_populates="company", cascade="all, delete-orphan")
    products = relationship("Product", back_populates="company", cascade="all, delete-orphan")
    orders = relationship("Order", back_populates="company", cascade="all, delete-orphan")
    support_faqs = relationship("SupportFAQ", back_populates="company", cascade="all, delete-orphan")


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    customer_id = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    company = relationship("Company", back_populates="customers")
    orders = relationship("Order", back_populates="customer")


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    product_id = Column(String, index=True, nullable=False)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    price = Column(Float, nullable=False)
    currency = Column(String, default="USD")
    stock_quantity = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    __table_args__ = (
        UniqueConstraint('company_id', 'product_id', name='_company_product_uc'),
    )

    company = relationship("Company", back_populates="products")
    order_items = relationship("OrderItem", back_populates="product")


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    order_id = Column(String, index=True, nullable=False)
    customer_id = Column(String, ForeignKey("customers.customer_id"), nullable=False, index=True)
    status = Column(String, nullable=False)  # processing, shipped, delivered, cancelled
    delivery_status = Column(String, nullable=False)  # in_transit, delivered, pending
    tracking_number = Column(String, nullable=True)
    total_amount = Column(Float, nullable=False)
    currency = Column(String, default="USD")
    estimated_delivery = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    __table_args__ = (
        UniqueConstraint('company_id', 'order_id', name='_company_order_uc'),
    )

    company = relationship("Company", back_populates="orders")
    customer = relationship("Customer", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan", overlaps="order_items,product")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    order_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Float, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ['company_id', 'order_id'],
            ['orders.company_id', 'orders.order_id'],
            name='fk_order_item_order'
        ),
        ForeignKeyConstraint(
            ['company_id', 'product_id'],
            ['products.company_id', 'products.product_id'],
            name='fk_order_item_product'
        ),
    )

    order = relationship("Order", back_populates="items", overlaps="order_items,product")
    product = relationship("Product", back_populates="order_items", overlaps="items,order")


class SupportFAQ(Base):
    __tablename__ = "support_faqs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    category = Column(String, index=True, nullable=False)
    question = Column(String, nullable=False)
    answer = Column(Text, nullable=False)
    keywords = Column(String, nullable=False)  # comma-separated keywords for search

    company = relationship("Company", back_populates="support_faqs")
