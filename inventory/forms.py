from datetime import date
from django import forms
from .models import Medicine, MedicineBatch, StockTransaction


class MedicineForm(forms.ModelForm):
    class Meta:
        model = Medicine
        fields = ['brand_name', 'generic_name', 'category', 'dosage_form', 'strength', 'reorder_level']

    def clean_brand_name(self):
        val = self.cleaned_data['brand_name'].strip()
        if not val:
            raise forms.ValidationError("Brand name cannot be blank.")
        return val

    def clean_generic_name(self):
        val = self.cleaned_data['generic_name'].strip()
        if not val:
            raise forms.ValidationError("Generic name cannot be blank.")
        return val

    def clean_strength(self):
        val = self.cleaned_data['strength'].strip()
        if not val:
            raise forms.ValidationError("Strength is required (e.g., 500mg).")
        return val

    def clean_reorder_level(self):
        level = self.cleaned_data.get('reorder_level')
        if level is None or level < 1:
            raise forms.ValidationError("Reorder level must be at least 1 unit.")
        return level


class MedicineBatchForm(forms.ModelForm):
    class Meta:
        model = MedicineBatch
        fields = ['medicine', 'batch_number', 'current_quantity', 'expiration_date']
        widgets = {
            'expiration_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def clean_batch_number(self):
        val = self.cleaned_data['batch_number'].strip()
        if not val:
            raise forms.ValidationError("Batch number cannot be blank.")
        return val

    def clean_current_quantity(self):
        qty = self.cleaned_data.get('current_quantity')
        if qty is None or qty < 0:
            raise forms.ValidationError("Initial batch quantity cannot be negative.")
        return qty

    def clean_expiration_date(self):
        exp = self.cleaned_data.get('expiration_date')
        if exp and exp <= date.today():
            raise forms.ValidationError("Expiration date must be a future date.")
        return exp


class StockTransactionForm(forms.ModelForm):
    class Meta:
        model = StockTransaction
        fields = ['batch', 'transaction_type', 'quantity_changed', 'remarks']

    def clean_quantity_changed(self):
        qty = self.cleaned_data.get('quantity_changed')
        if qty is None or qty <= 0:
            raise forms.ValidationError("Quantity must be greater than zero.")
        return qty

    def clean(self):
        cleaned_data = super().clean()
        batch = cleaned_data.get('batch')
        tx_type = cleaned_data.get('transaction_type')
        qty = cleaned_data.get('quantity_changed')

        if batch and tx_type == 'STOCK_OUT':
            if batch.expiration_date <= date.today():
                raise forms.ValidationError(
                    f"Batch {batch.batch_number} is expired ({batch.expiration_date}) and cannot be dispensed."
                )
            if qty and qty > batch.current_quantity:
                raise forms.ValidationError(
                    f"Cannot dispense {qty} units. Only {batch.current_quantity} units available in Batch {batch.batch_number}."
                )
        return cleaned_data