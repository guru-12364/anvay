from django.db import models


class AIChatbot(models.Model):
    """Rule-based botanical and platform knowledge base entry."""

    chat_id = models.AutoField(primary_key=True)
    chat_rules = models.TextField(max_length=50)
    chat_question = models.TextField(max_length=50)
    chat_response = models.TextField(max_length=100)

    class Meta:
        db_table = 'AIChatbot'

    def __str__(self):
        return f"Rule #{self.chat_id}: {self.chat_question}"


class ChatHistory(models.Model):
    """Logs customer/user queries, optional plant image uploads, and bot responses."""

    history_id = models.AutoField(primary_key=True)
    c_id = models.ForeignKey(
        'profile_app.Customer',
        on_delete=models.CASCADE,
        related_name='chat_histories',
        null=True,
        blank=True,
    )
    user_role = models.CharField(max_length=15, default='Guest')
    user_name = models.CharField(max_length=25, default='Guest')
    user_message = models.TextField()
    uploaded_image = models.ImageField(upload_to='chatbot_uploads/', null=True, blank=True)
    bot_response = models.TextField()
    matched_rule = models.ForeignKey(
        AIChatbot, on_delete=models.SET_NULL, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ChatHistory'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user_name}: {self.user_message[:30]}"
