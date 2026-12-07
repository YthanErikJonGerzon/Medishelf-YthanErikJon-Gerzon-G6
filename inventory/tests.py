from datetime import date, timedelta
from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from .models import Medicine, MedicineBatch, StockTransaction, AuditLog

User = get_user_model()


class InventoryHardeningTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin_test',
            email='admin@medishelf.local',
            password='StrongPassword123!',
            role='Admin',
        )
        self.staff = User.objects.create_user(
            username='staff_test',
            email='staff@medishelf.local',
            password='StrongPassword123!',
            role='Staff',
        )
        self.viewer = User.objects.create_user(
            username='viewer_test',
            email='viewer@medishelf.local',
            password='StrongPassword123!',
            role='Viewer',
        )

        self.medicine = Medicine.objects.create(
            brand_name='Biogesic',
            generic_name='Paracetamol',
            category='Analgesic',
            dosage_form='Tablet',
            strength='500mg',
            reorder_level=20,
            created_by=self.admin,
        )
        self.valid_batch = MedicineBatch.objects.create(
            medicine=self.medicine,
            batch_number='LOT-VALID-01',
            current_quantity=50,
            expiration_date=date.today() + timedelta(days=180),
            created_by=self.admin,
        )
        self.expired_batch = MedicineBatch.objects.create(
            medicine=self.medicine,
            batch_number='LOT-EXP-01',
            current_quantity=15,
            expiration_date=date.today() - timedelta(days=5),
            created_by=self.admin,
        )

    # 1. Login Required Test
    def test_unauthenticated_user_redirected_to_login(self):
        response = self.client.get(reverse('medicine_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response.url)

    # 2. Blocked Access / Role Enforcement via Direct URL Manipulation
    def test_viewer_blocked_from_creating_or_deleting_medicine(self):
        self.client.login(username='viewer_test', password='StrongPassword123!')
        create_resp = self.client.post(reverse('medicine_create'), {
            'brand_name': 'UnauthorizedMed',
            'generic_name': 'Test',
            'category': 'Other',
            'dosage_form': 'Tablet',
            'strength': '100mg',
            'reorder_level': 10,
        })
        self.assertIn(create_resp.status_code, [302, 403])
        self.assertFalse(Medicine.objects.filter(brand_name='UnauthorizedMed').exists())

        delete_resp = self.client.post(reverse('medicine_delete', args=[self.medicine.pk]))
        self.assertIn(delete_resp.status_code, [302, 403])
        self.assertTrue(Medicine.objects.filter(pk=self.medicine.pk).exists())

    # 3. Blocked Staff Access to Admin-Only Audit Logs & Delete
    def test_staff_blocked_from_admin_audit_logs_and_delete(self):
        self.client.login(username='staff_test', password='StrongPassword123!')
        audit_resp = self.client.get(reverse('audit_log_list'))
        self.assertIn(audit_resp.status_code, [302, 403])

        delete_resp = self.client.post(reverse('medicine_delete', args=[self.medicine.pk]))
        self.assertIn(delete_resp.status_code, [302, 403])
        self.assertTrue(Medicine.objects.filter(pk=self.medicine.pk).exists())

    # 4. Valid Input: Create Medicine & Audit Log
    def test_staff_can_create_medicine_with_valid_input(self):
        self.client.login(username='staff_test', password='StrongPassword123!')
        response = self.client.post(reverse('medicine_create'), {
            'brand_name': 'Amoxil',
            'generic_name': 'Amoxicillin',
            'category': 'Antibiotic',
            'dosage_form': 'Capsule',
            'strength': '500mg',
            'reorder_level': 15,
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Medicine.objects.filter(brand_name='Amoxil').exists())
        self.assertTrue(AuditLog.objects.filter(action_performed__icontains='Amoxil').exists())

    # 5. Invalid Input: Past Expiration Date Rejected on New Batch
    def test_batch_creation_rejects_past_expiration_date(self):
        self.client.login(username='staff_test', password='StrongPassword123!')
        response = self.client.post(reverse('batch_create'), {
            'medicine': self.medicine.pk,
            'batch_number': 'LOT-PAST-99',
            'current_quantity': 25,
            'expiration_date': (date.today() - timedelta(days=1)).isoformat(),
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MedicineBatch.objects.filter(batch_number='LOT-PAST-99').exists())

    # 6. Invalid Input: Over-Dispensing (Negative Stock Prevention)
    def test_stock_out_rejects_quantity_exceeding_available_stock(self):
        self.client.login(username='staff_test', password='StrongPassword123!')
        response = self.client.post(reverse('record_transaction'), {
            'batch': self.valid_batch.pk,
            'transaction_type': 'STOCK_OUT',
            'quantity_changed': 999,
            'remarks': 'Attempt over-dispense',
        })
        self.assertEqual(response.status_code, 200)
        self.valid_batch.refresh_from_db()
        self.assertEqual(self.valid_batch.current_quantity, 50)
        self.assertEqual(StockTransaction.objects.count(), 0)

    # 7. Invalid Input: Dispensing from Expired Batch Blocked
    def test_stock_out_rejects_expired_batch(self):
        self.client.login(username='staff_test', password='StrongPassword123!')
        response = self.client.post(reverse('record_transaction'), {
            'batch': self.expired_batch.pk,
            'transaction_type': 'STOCK_OUT',
            'quantity_changed': 5,
            'remarks': 'Attempt expired dispense',
        })
        self.assertEqual(response.status_code, 200)
        self.expired_batch.refresh_from_db()
        self.assertEqual(self.expired_batch.current_quantity, 15)

    # 8. Valid Stock-Out & Atomic Quantity Deduction + Audit Log
    def test_valid_stock_out_deducts_quantity_and_creates_audit_log(self):
        self.client.login(username='staff_test', password='StrongPassword123!')
        response = self.client.post(reverse('record_transaction'), {
            'batch': self.valid_batch.pk,
            'transaction_type': 'STOCK_OUT',
            'quantity_changed': 10,
            'remarks': 'Dispensed to clinic patient',
        })
        self.assertEqual(response.status_code, 302)
        self.valid_batch.refresh_from_db()
        self.assertEqual(self.valid_batch.current_quantity, 40)
        self.assertEqual(StockTransaction.objects.count(), 1)
        self.assertTrue(AuditLog.objects.filter(action_performed__icontains='Qty: 10').exists())

    # 9. Invalid URL / Non-Existent ID Returns 404 Without Crashing
    def test_nonexistent_medicine_id_returns_404(self):
        self.client.login(username='admin_test', password='StrongPassword123!')
        response = self.client.get(reverse('medicine_update', args=[99999]))
        self.assertEqual(response.status_code, 404)

    # 10. GET Request to Delete URL Does Not Delete Record
    def test_get_request_to_delete_view_does_not_delete_medicine(self):
        self.client.login(username='admin_test', password='StrongPassword123!')
        response = self.client.get(reverse('medicine_delete', args=[self.medicine.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Medicine.objects.filter(pk=self.medicine.pk).exists())