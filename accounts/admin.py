from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm

from .models import User


class OptionalPhone:
    """Superusers have no phone, so the admin must not insist on one."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'phone' in self.fields:
            self.fields['phone'].required = False


class AccountCreationForm(OptionalPhone, AdminUserCreationForm):
    class Meta:
        model = User
        fields = ('email', 'name', 'phone')


class AccountChangeForm(OptionalPhone, UserChangeForm):
    class Meta:
        model = User
        fields = '__all__'


@admin.register(User)
class AccountAdmin(UserAdmin):
    """Django's UserAdmin, adjusted because this model has no username."""

    def save_model(self, request, obj, form, change):
        if not change:  # added by an admin, so signup must not overwrite it
            obj.is_verified = True
        super().save_model(request, obj, form, change)

    form = AccountChangeForm
    add_form = AccountCreationForm
    list_display = ('email', 'name', 'phone', 'is_active', 'is_verified', 'is_staff')
    list_filter = ('is_active', 'is_verified', 'is_staff')
    search_fields = ('email', 'name', 'phone')
    ordering = ('email',)
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Profile', {'fields': ('name', 'phone')}),
        ('Permissions', {'fields': (
            'is_active', 'is_verified', 'is_staff', 'is_superuser', 'groups', 'user_permissions',
        )}),
        ('Dates', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'name', 'phone', 'usable_password', 'password1', 'password2'),
        }),
    )
