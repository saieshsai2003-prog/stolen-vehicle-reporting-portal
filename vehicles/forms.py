<<<<<<< HEAD
import re
from django import forms
from django.contrib.auth.models import User
from .models import Vehicle, StolenVehicleReport, UserProfile


def normalize_indian_mobile(value):
    """Normalize and validate an Indian 10-digit mobile number."""
    digits = re.sub(r"[\s\-()]+", "", str(value or "").strip())
    if digits.startswith("+91") and len(digits) == 13:
        digits = digits[3:]
    elif digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise forms.ValidationError(
            "Please enter a valid 10-digit Indian mobile number (starting with 6, 7, 8, or 9)."
        )
    return digits


class VehicleForm(forms.ModelForm):
    dont_know_chassis = forms.BooleanField(
        required=False,
        label="I don't know my chassis number.",
    )
    dont_know_engine = forms.BooleanField(
        required=False,
        label="I don't know my engine number.",
    )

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

        self.fields["registration_number"].required = True
        self.fields["color"].required = True
        self.fields["vehicle_type"].required = False
        self.fields["make"].required = False
        self.fields["model"].required = False
        self.fields["year"].required = False
        self.fields["chassis_number"].required = False
        self.fields["engine_number"].required = False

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

        self.fields["registration_number"].widget.attrs.update({
            "placeholder": "e.g. KL07AB1234",
        })
        self.fields["color"].widget.attrs.update({
            "placeholder": "e.g. White, Black, Silver",
        })
        self.fields["make"].widget.attrs.update({
            "placeholder": "e.g. Maruti, Hyundai, Honda (Optional)",
        })
        self.fields["model"].widget.attrs.update({
            "placeholder": "e.g. Swift, Activa, Creta (Optional)",
        })
        self.fields["year"].widget.attrs.update({
            "placeholder": "e.g. 2022 (Optional)",
        })
        self.fields["chassis_number"].widget.attrs.update({
            "maxlength": "16",
            "placeholder": "16-character Chassis Number (Optional)",
        })
        self.fields["engine_number"].widget.attrs.update({
            "maxlength": "16",
            "placeholder": "16-character Engine Number (Optional)",
        })

    def clean_registration_number(self):
        registration = self.cleaned_data["registration_number"]
        return registration.upper().replace(" ", "").replace("-", "")

    def clean_vehicle_type(self):
        return self.cleaned_data.get("vehicle_type") or "Other"

    def clean_make(self):
        return (self.cleaned_data.get("make") or "").strip().upper()

    def clean_model(self):
        return (self.cleaned_data.get("model") or "").strip().upper()

    def clean_color(self):
        return (self.cleaned_data.get("color") or "").strip().upper()

    def clean_chassis_number(self):
        if self.data.get("dont_know_chassis"):
            return None
        val = (self.cleaned_data.get("chassis_number") or "").strip().replace(" ", "").upper()
        if not val:
            return None
        if not val.isalnum() or len(val) != 16:
            raise forms.ValidationError(
                "Chassis number must be exactly 16 alphanumeric characters."
            )
        if Vehicle.objects.filter(chassis_number=val).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(
                "A vehicle with this chassis number is already registered."
            )
        return val

    def clean_engine_number(self):
        if self.data.get("dont_know_engine"):
            return None
        val = (self.cleaned_data.get("engine_number") or "").strip().replace(" ", "").upper()
        if not val:
            return None
        if not val.isalnum() or len(val) != 16:
            raise forms.ValidationError(
                "Engine number must be exactly 16 alphanumeric characters."
            )
        if Vehicle.objects.filter(engine_number=val).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(
                "A vehicle with this engine number is already registered."
            )
        return val

class StolenVehicleReportForm(forms.ModelForm):

    class Meta:
        model = StolenVehicleReport

        fields = [
            "vehicle_image",
            "document",
            "theft_date",
            "occurrence_time",
            "theft_location",
            "complainant_mobile",
            "complainant_guardian_name",
            "complainant_address",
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
            "occurrence_time": forms.TextInput(
                attrs={"placeholder": "e.g. Around 10:30 PM (Optional)"}
            ),
            "complainant_mobile": forms.TextInput(
                attrs={
                    "placeholder": "10-digit Mobile Number (e.g. 9876543210)",
                    "maxlength": "15",
                    "inputmode": "numeric",
                    "required": "required",
                }
            ),
            "complainant_guardian_name": forms.TextInput(
                attrs={"placeholder": "Father's / Husband's Name (Optional)"}
            ),
            "complainant_address": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Your residential address for FIR records (Optional)"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["occurrence_time"].required = False
        self.fields["complainant_mobile"].required = True
        self.fields["complainant_guardian_name"].required = False
        self.fields["complainant_address"].required = False

    def clean_complainant_mobile(self):
        return normalize_indian_mobile(self.cleaned_data.get("complainant_mobile"))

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

    address = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "rows": 2,
                "placeholder": "Enter your residential address (Optional)"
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

    address = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Enter your residential address (house/street, locality, district, PIN)"
            }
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
        required=False,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Optional station contact person"
            }
        )
    )

    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "placeholder": "Enter police station email address"
            }
        )
    )

    phone_number = forms.CharField(
        max_length=15,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Enter police station contact number"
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

=======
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

>>>>>>> d0afe44a9b289cdeadb6bbb7fb45e9ba7022b1dc
        return cleaned_data