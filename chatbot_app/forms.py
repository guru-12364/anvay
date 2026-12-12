import re
from django import forms
from .models import AIChatbot


class AIChatbotRuleForm(forms.ModelForm):
    """Validated form for Admin and Gardener AI Chatbot FAQ knowledge entries."""

    class Meta:
        model = AIChatbot
        fields = ['chat_rules', 'chat_question', 'chat_response']
        widgets = {
            'chat_rules': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'required': 'required',
                    'minlength': '2',
                    'maxlength': '50',
                    'placeholder': 'Comma keywords e.g. water,watering,moisture',
                }
            ),
            'chat_question': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'required': 'required',
                    'minlength': '5',
                    'maxlength': '50',
                    'placeholder': 'Sample question (5-50 chars)',
                }
            ),
            'chat_response': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 3,
                    'required': 'required',
                    'minlength': '5',
                    'maxlength': '100',
                    'placeholder': 'Concise botanical or policy answer (5-100 chars)',
                }
            ),
        }

    def clean_chat_rules(self):
        raw = (self.cleaned_data.get('chat_rules') or '').strip()
        tokens = [t.strip().lower() for t in raw.split(',') if t.strip()]
        normalized = ','.join(tokens)
        if not tokens or len(normalized) < 2 or len(normalized) > 50 or not re.search(r'[a-z0-9]', normalized):
            raise forms.ValidationError('Provide 1 or more comma-separated keywords (2-50 chars total).')
        return normalized

    def clean_chat_question(self):
        q = ' '.join((self.cleaned_data.get('chat_question') or '').split())
        if len(q) < 5 or len(q) > 50 or not re.search(r'[A-Za-z]', q):
            raise forms.ValidationError('Question must be 5-50 characters and contain letters.')
        return q

    def clean_chat_response(self):
        resp = ' '.join((self.cleaned_data.get('chat_response') or '').split())
        if len(resp) < 5 or len(resp) > 100 or not re.search(r'[A-Za-z]', resp):
            raise forms.ValidationError('Response must be 5-100 characters and contain letters.')
        return resp
