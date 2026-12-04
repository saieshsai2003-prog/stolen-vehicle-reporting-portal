from django import forms
from django.contrib.auth.models import User
from .models import Vehicle, StolenVehicleReport, UserProfile


class VehicleForm(forms.ModelForm):

    class Meta:
        model = Vehicle
        fields = [
            "registration_number",
            "vehicle_type",
            "make",
            "model",
            "color",
            "year",
            "chassis_number",
            "engine_number",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name in [
            "registration_number",
            "make",
            "model",
            "color",
            "chassis_number",
            "engine_number",
        ]:
            self.fields[field_name].widget.attrs.update({
                "style": "text-transform: uppercase;"
            })

    def clean_registration_number(self):
        registration = self.cleaned_data["registration_number"]
        return registration.upper().replace(" ", "").replace("-", "")

    def clean_make(self):
        return self.cleaned_data["make"].upper()

    def clean_model(self):
        return self.cleaned_data["model"].upper()

    def clean_color(self):
        return self.cleaned_data["color"].upper()

    def clean_chassis_number(self):
        return self.cleaned_data["chassis_number"].upper()

    def clean_engine_number(self):
        return self.cleaned_data["engine_number"].upper()

class StolenVehicleReportForm(forms.ModelForm):

    class Meta:
        model = StolenVehicleReport

        fields = [
            "vehicle_image",
            "document",
            "theft_date",
            "theft_location",
            "description",
        ]

        widgets = {
            "vehicle_image": forms.ClearableFileInput(
                attrs={"accept": "image/*"}
            ),

            "document": forms.ClearableFileInput(
                attrs={
                    "accept": ".pdf,.doc,.docx,.jpg,.jpeg,.png"
                }
            ),

            "theft_date": forms.DateInput(
                attrs={"type": "date"}
            ),
        }

    def clean_theft_location(self):
        return self.cleaned_data["theft_location"].upper()

    def clean_description(self):
        return self.cleaned_data["description"].upper()


class RegistrationForm(forms.Form):

    full_name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Enter your full name"
            }
        )
    )

    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "placeholder": "Enter your email address"
            }
        )
    )

    phone_number = forms.CharField(
        max_length=15,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Enter your phone number"
            }
        )
    )

    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Choose a username"
            }
        )
    )

    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Enter your password"
            }
        )
    )

    confirm_password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Confirm your password"
            }
        )
    )

    def clean_username(self):
        username = self.cleaned_data["username"]

        if User.objects.filter(username=username).exists():
            raise forms.ValidationError(
                "Username already exists."
            )

        return username

    def clean_email(self):
        email = self.cleaned_data["email"]

        if User.objects.filter(email=email).exists():
            raise forms.ValidationError(
                "Email address already exists."
            )

        return email

    def clean_phone_number(self):
        phone = self.cleaned_data["phone_number"]

        if not phone.isdigit():
            raise forms.ValidationError(
                "Phone number must contain only digits."
            )

        if len(phone) < 10 or len(phone) > 15:
            raise forms.ValidationError(
                "Enter a valid phone number."
            )

        return phone

    def clean(self):
        cleaned_data = super().clean()

        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")

        if password and confirm_password:

            if password != confirm_password:
                raise forms.ValidationError(
                    "Passwords do not match."
                )

        return cleaned_data

class EditProfileForm(forms.Form):
    full_name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(
            attrs={"placeholder": "Enter your full name"}
        )
    )

    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(
            attrs={"placeholder": "Enter your email address"}
        )
    )

    phone_number = forms.CharField(
        max_length=15,
        widget=forms.TextInput(
            attrs={"placeholder": "Enter your phone number"}
        )
    )

    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(
            attrs={"placeholder": "Choose a username"}
        )
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_username(self):
        username = self.cleaned_data["username"]

        if User.objects.filter(
            username=username
        ).exclude(
            id=self.user.id
        ).exists():
            raise forms.ValidationError(
                "Username already exists."
            )

        return username

    def clean_email(self):
        email = self.cleaned_data["email"]

        if User.objects.filter(
            email=email
        ).exclude(
            id=self.user.id
        ).exists():
            raise forms.ValidationError(
                "Email address already exists."
            )

        return email

    def clean_phone_number(self):
        phone = self.cleaned_data["phone_number"]

        if not phone.isdigit():
            raise forms.ValidationError(
                "Phone number must contain only digits."
            )

        if len(phone) < 10 or len(phone) > 15:
            raise forms.ValidationError(
                "Enter a valid phone number."
            )

        return phone


class OfficerProfileForm(forms.Form):

    full_name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Enter your full name"
            }
        )
    )

    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "placeholder": "Enter your email address"
            }
        )
    )

    phone_number = forms.CharField(
        max_length=15,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Enter your phone number"
            }
        )
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.user = user

    def clean_email(self):

        email = self.cleaned_data["email"]

        if User.objects.filter(
            email=email
        ).exclude(
            id=self.user.id
        ).exists():

            raise forms.ValidationError(
                "Email address already exists."
            )

        return email

    def clean_phone_number(self):

        phone = self.cleaned_data["phone_number"]

        if not phone.isdigit():

            raise forms.ValidationError(
                "Phone number must contain only digits."
            )

        if len(phone) < 10 or len(phone) > 15:

            raise forms.ValidationError(
                "Enter a valid phone number."
            )

        return phone


class OfficerChangePasswordForm(forms.Form):

    current_password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Enter current password"
            }
        )
    )

    new_password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Enter new password"
            }
        )
    )

    confirm_password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Confirm new password"
            }
        )
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.user = user

    def clean_current_password(self):

        password = self.cleaned_data["current_password"]

        if not self.user.check_password(password):

            raise forms.ValidationError(
                "Current password is incorrect."
            )

        return password

    def clean(self):

        cleaned_data = super().clean()

        new_password = cleaned_data.get(
            "new_password"
        )

        confirm_password = cleaned_data.get(
            "confirm_password"
        )

        if new_password and confirm_password:

            if new_password != confirm_password:

                raise forms.ValidationError(
                    "New passwords do not match."
                )

        return cleaned_data