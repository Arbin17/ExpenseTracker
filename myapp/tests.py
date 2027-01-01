from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Expense, GroupInvite, RoommateGroup


class RoommateTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('owner')
        self.mate = User.objects.create_user('mate', password='blue-Moon-493')
        self.client.force_login(self.owner)
        response = self.client.post('/create-group/', {'name': 'Flat'}, follow=True)
        self.assertContains(response, 'Create 7-day invite link')
        self.group = RoommateGroup.objects.get()
        self.renew = reverse('renew_invite', args=[self.group.pk])
        response = self.client.post(self.renew, follow=True)
        self.link = reverse('join_group', args=[GroupInvite.objects.get().token])
        self.assertContains(response, 'http://testserver' + self.link)
        self.add = reverse('add_expense', args=[self.group.pk])
        self.bill = {'title': 'Rent', 'amount': '300.00', 'category': 'rent'}

    def test_login_and_share(self):
        self.client.post(self.add, self.bill)
        old = Expense.objects.get()
        self.client.logout()
        self.assertRedirects(self.client.get(self.link), '/login/')
        response = self.client.post('/login/', {'username': 'mate', 'password': 'blue-Moon-493'}, follow=True)
        self.assertContains(response, 'Join Flat?')
        self.assertFalse(self.group.members.exists())
        self.client.post(self.add, self.bill)
        self.assertEqual(Expense.objects.count(), 1)
        self.client.post(self.link)
        self.client.post(self.link)
        self.assertEqual(self.group.members.count(), 1)
        self.assertEqual(old.get_individual_share(), 300)
        self.client.post(self.add, self.bill)
        expense = Expense.objects.get(paid_by=self.mate)
        self.assertContains(self.client.get(reverse('expense_detail', args=[expense.pk])), '150.00')
        summary = self.client.get(reverse('monthly_summary', args=[self.group.pk]))
        self.assertEqual(summary.context['member_data'][self.mate]['balance'], Decimal('150'))
        self.assertEqual(self.client.post(self.renew).status_code, 404)
        self.client.force_login(self.owner)
        self.client.post(reverse('remove_roommate', args=[self.group.pk, self.mate.pk]))
        self.client.force_login(self.mate)
        self.assertEqual(self.client.post(self.link).status_code, 410)
        self.client.post(reverse('delete_expense', args=[expense.pk]))
        self.assertTrue(Expense.objects.filter(pk=expense.pk).exists())

    def test_registration(self):
        self.client.logout()
        self.client.get(self.link)
        self.assertEqual(self.client.post('/register/', {}).status_code, 200)
        response = self.client.post('/register/', dict(username='newmate', first_name='New',
            last_name='Mate', email='test@example.com', password1='Green!9205tide', password2='Green!9205tide'))
        self.assertRedirects(response, self.link)
        self.client.post(self.link)
        self.assertTrue(self.group.members.filter(user__username='newmate').exists())

    def test_rotation_expiry_and_self_join(self):
        self.client.post(self.link)
        self.assertFalse(self.group.members.exists())
        self.client.post(self.renew)
        self.assertEqual(self.client.get(self.link).status_code, 410)
        invite = GroupInvite.objects.get()
        invite.created_at -= timedelta(days=8)
        invite.save()
        self.assertEqual(self.client.post(reverse('join_group', args=[invite.token])).status_code, 410)

    def test_exclusions(self):
        self.client.force_login(self.mate)
        self.client.post(self.link)
        self.client.post(self.add, dict(self.bill, excluded_members=[self.owner.pk, self.mate.pk]))
        self.assertFalse(Expense.objects.exists())
        self.client.post(self.add, dict(self.bill, excluded_members=[self.owner.pk]))
        expense = Expense.objects.get()
        self.assertEqual(expense.get_participating_members(), [self.mate])
        self.assertContains(self.client.get(reverse('edit_expense', args=[expense.pk])), 'checked')
