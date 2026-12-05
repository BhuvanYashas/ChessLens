from django import forms

from .models import Scan


class ScanForm(forms.ModelForm):
    class Meta:
        model = Scan
        fields = ["image", "side_to_move"]
        widgets = {
            "side_to_move": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["image"].widget.attrs.update({"accept": "image/*"})
        self.fields["side_to_move"].initial = "w"
