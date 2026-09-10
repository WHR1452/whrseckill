"""
购物车后台注册。
"""
from django.contrib import admin

from .models import Cart, CartItem


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'guest_token', 'updated_at')
    search_fields = ('user__username', 'guest_token')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ('id', 'cart', 'product', 'quantity', 'selected', 'created_at')
    search_fields = ('product__name', 'cart__guest_token')
    readonly_fields = ('created_at', 'updated_at')
