from django import forms


class WellnessQueryForm(forms.Form):
    query = forms.CharField(
        label="",
        max_length=1000,
        widget=forms.TextInput(attrs={
            "class": "w-full rounded-2xl border border-[#f0dee2] bg-[#fff8f9] px-4 py-3 text-sm text-[#3b1e2f] focus:outline-none focus:ring-2 focus:ring-[#e1315b]/15",
            "placeholder": "e.g. What should I eat this week?",
            "autocomplete": "off",
        }),
    )