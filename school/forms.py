from django import forms
from .models import Barrier, Closure, Issue, Intervention, Notice, Student


class StudentForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ["admission_no", "name", "gender", "classroom", "guardian_phone"]


class InterventionForm(forms.ModelForm):
    class Meta:
        model = Intervention
        fields = ["note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 2, "placeholder": "e.g. Met parent, arranged extra Maths class"})}


class NoticeForm(forms.ModelForm):
    class Meta:
        model = Notice
        fields = ["title", "body"]
        widgets = {"body": forms.Textarea(attrs={"rows": 2})}


class BarrierForm(forms.ModelForm):
    class Meta:
        model = Barrier
        fields = ["student", "kind", "support"]


class IssueForm(forms.ModelForm):
    class Meta:
        model = Issue
        fields = ["category", "description", "urgent"]


class ClosureForm(forms.ModelForm):
    class Meta:
        model = Closure
        fields = ["date", "reason"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"})}
