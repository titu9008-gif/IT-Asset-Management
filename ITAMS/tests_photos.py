import io

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from .images import MAX_PHOTOS_PER_REPORT
from .models import AssetDamage, DamagePhoto
from .tests import ITAMSBase


def img_file(name='p.png', fmt='PNG', size=(40, 30), mode='RGB'):
    buf = io.BytesIO()
    Image.new(mode, size, (200, 30, 30) if mode == 'RGB' else (200, 30, 30, 128)).save(buf, fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type='application/octet-stream')


class DamagePhotoTests(ITAMSBase):
    def setUp(self):
        super().setUp()
        self.damage = AssetDamage.objects.create(asset=self.laptop, description='cracked screen')
        self.add = reverse('ITAMS:damage_photo_upload', args=[self.damage.pk])
        self.page = reverse('ITAMS:damage_detail', args=[self.damage.pk])

    def test_admin_uploads_and_views_photo(self):
        r = self.client.post(self.add, {'photos': [img_file('a.png'), img_file('b.gif', 'GIF'), img_file('c.png', mode='RGBA')]}, follow=True)
        self.assertEqual(DamagePhoto.objects.count(), 3)
        self.assertContains(r, '3 photos added')
        ph = DamagePhoto.objects.first()
        got = self.client.get(reverse('ITAMS:damage_photo', args=[self.damage.pk, ph.pk]))
        self.assertEqual(got['Content-Type'], 'image/jpeg')
        self.assertEqual(got['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(Image.open(io.BytesIO(got.content)).format, 'JPEG')
        self.assertContains(self.client.get(self.page), f'/damages/{self.damage.pk}/photos/{ph.pk}/')

    def test_large_picture_is_shrunk(self):
        self.client.post(self.add, {'photos': img_file('big.png', size=(4000, 2000))})
        self.assertEqual(max(Image.open(io.BytesIO(bytes(DamagePhoto.objects.get().image))).size), 1600)

    def test_rejects_non_images_and_disguised_files(self):
        bad = [SimpleUploadedFile('x.jpg', b'<?php echo 1;', content_type='image/jpeg'),
               SimpleUploadedFile('y.png', b'', content_type='image/png'),
               SimpleUploadedFile('z.svg', b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', content_type='image/svg+xml')]
        r = self.client.post(self.add, {'photos': bad}, follow=True)
        self.assertEqual(DamagePhoto.objects.count(), 0)
        self.assertContains(r, 'not a readable picture')

    def test_one_bad_file_does_not_block_good_ones(self):
        self.client.post(self.add, {'photos': [SimpleUploadedFile('x.jpg', b'junk'), img_file()]})
        self.assertEqual(DamagePhoto.objects.count(), 1)

    def test_no_file_chosen(self):
        r = self.client.post(self.add, {}, follow=True)
        self.assertContains(r, 'Choose at least one picture')

    def test_photo_limit(self):
        self.client.post(self.add, {'photos': [img_file() for _ in range(MAX_PHOTOS_PER_REPORT + 2)]}, follow=True)
        self.assertEqual(DamagePhoto.objects.count(), MAX_PHOTOS_PER_REPORT)
        r = self.client.post(self.add, {'photos': img_file()}, follow=True)
        self.assertContains(r, 'maximum')
        self.assertEqual(DamagePhoto.objects.count(), MAX_PHOTOS_PER_REPORT)

    def test_delete_photo_and_wrong_report_is_404(self):
        self.client.post(self.add, {'photos': img_file()})
        ph = DamagePhoto.objects.get()
        other = AssetDamage.objects.create(asset=self.switch, description='x')
        self.assertEqual(self.client.get(reverse('ITAMS:damage_photo', args=[other.pk, ph.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('ITAMS:damage_photo_delete', args=[other.pk, ph.pk])).status_code, 404)
        self.client.post(reverse('ITAMS:damage_photo_delete', args=[self.damage.pk, ph.pk]))
        self.assertEqual(DamagePhoto.objects.count(), 0)
        self.assertEqual(self.client.get(reverse('ITAMS:damage_photo_delete', args=[self.damage.pk, 1])).status_code, 405)

    def test_deleting_report_removes_its_photos(self):
        self.client.post(self.add, {'photos': img_file()})
        self.client.post(reverse('ITAMS:module_delete', args=['damages', self.damage.pk]))
        self.assertFalse(AssetDamage.objects.filter(pk=self.damage.pk).exists())
        self.assertEqual(DamagePhoto.objects.count(), 0)

    def test_read_only_user_can_view_but_not_change(self):
        self.client.post(self.add, {'photos': img_file()})
        ph = DamagePhoto.objects.get()
        User.objects.create_user('viewer', 'v@x.com', 'pw'); self.client.login(username='viewer', password='pw')
        html = self.client.get(self.page).content.decode()
        self.assertIn('photos/%d/' % ph.pk, html); self.assertNotIn('Upload', html); self.assertNotIn('Remove photo', html)
        self.assertEqual(self.client.get(reverse('ITAMS:damage_photo', args=[self.damage.pk, ph.pk])).status_code, 200)
        self.client.post(self.add, {'photos': img_file()}); self.client.post(reverse('ITAMS:damage_photo_delete', args=[self.damage.pk, ph.pk]))
        self.assertEqual(DamagePhoto.objects.count(), 1)

    def test_login_required_and_list_link(self):
        self.assertContains(self.client.get(reverse('ITAMS:module_list', args=['damages'])), self.page)
        self.client.logout()
        for url in [self.page, reverse('ITAMS:damage_photo', args=[self.damage.pk, 1])]:
            self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.post(self.add, {'photos': img_file()}).status_code, 302)
        self.assertEqual(DamagePhoto.objects.count(), 0)


class SeedMoreDataTests(ITAMSBase):
    def run_seed(self, *args):
        import io
        from django.core.management import call_command
        out = io.StringIO(); call_command('seed_more_data', *args, stdout=out, stderr=io.StringIO()); return out.getvalue()

    def test_adds_data_once_and_is_consistent(self):
        from .models import Asset, AssetAssignment, Employee
        before = Asset.objects.count()
        self.assertIn('added', self.run_seed())
        after = Asset.objects.count(); self.assertEqual(after - before, 24)
        self.assertEqual(Employee.objects.filter(employee_code__startswith='EMP-10').count() >= 8, True)
        counts = [m.objects.count() for m in (Asset, AssetAssignment, Employee)]
        self.assertIn('nothing new', self.run_seed())  # second run adds nothing
        self.assertEqual(counts, [m.objects.count() for m in (Asset, AssetAssignment, Employee)])
        for a in Asset.objects.filter(asset_code__in=['AST-0010', 'AST-0016']): self.assertEqual(a.status, 'Damaged')
        self.assertEqual(Asset.objects.get(asset_code='AST-0029').status, 'Retired')
        self.assertEqual(Asset.objects.get(asset_code='AST-0028').status, 'Under Service')
        self.assertEqual(Asset.objects.get(asset_code='AST-0007').status, 'Assigned')
        for a in Asset.objects.all():
            self.assertLessEqual(a.assignments.filter(status='Assigned').count(), 1)
            a.full_clean(exclude=['category', 'department'])

    def test_if_env_flag(self):
        import os
        from .models import Asset
        os.environ.pop('SEED_MORE_DATA', None); n = Asset.objects.count()
        self.assertIn('skipping', self.run_seed('--if-env')); self.assertEqual(Asset.objects.count(), n)
        os.environ['SEED_MORE_DATA'] = 'true'
        try: self.run_seed('--if-env')
        finally: os.environ.pop('SEED_MORE_DATA', None)
        self.assertGreater(Asset.objects.count(), n)


class PhotosOnFormTests(ITAMSBase):
    def post(self, files, **extra):
        data = {'asset': self.laptop.pk, 'reported_date': '2026-12-01', 'reported_by': 'Me', 'description': 'cracked screen', 'resolution': '', 'status': 'Reported', 'photos': files}
        data.update(extra)
        return self.client.post(reverse('ITAMS:module_create', args=['damages']), data, follow=True)

    def test_form_has_photo_input(self):
        html = self.client.get(reverse('ITAMS:module_create', args=['damages'])).content.decode()
        self.assertIn('name="photos"', html); self.assertIn('multipart/form-data', html)
        self.assertNotIn('name="photos"', self.client.get(reverse('ITAMS:module_create', args=['categories'])).content.decode())

    def test_create_report_with_photos_in_one_step(self):
        r = self.post([img_file('a.png'), img_file('b.png')])
        d = AssetDamage.objects.get(description='cracked screen')
        self.assertEqual(d.photos.count(), 2)
        self.assertContains(r, 'created successfully with 2 photos')
        self.assertEqual(d.photos.first().uploaded_by, 'admin')

    def test_create_report_without_photos_still_works(self):
        r = self.post([])
        self.assertEqual(AssetDamage.objects.get(description='cracked screen').photos.count(), 0)
        self.assertContains(r, 'created successfully.')

    def test_bad_file_blocks_the_whole_save(self):
        bad = SimpleUploadedFile('x.txt', b'not a picture', content_type='text/plain')
        r = self.post([img_file('ok.png'), bad])
        self.assertFalse(AssetDamage.objects.filter(description='cracked screen').exists())
        self.assertEqual(DamagePhoto.objects.count(), 0)
        self.assertContains(r, 'not a readable picture')

    def test_too_many_photos(self):
        r = self.post([img_file(f'{i}.png') for i in range(MAX_PHOTOS_PER_REPORT + 1)])
        self.assertFalse(AssetDamage.objects.filter(description='cracked screen').exists())
        self.assertContains(r, 'at most')

    def test_invalid_form_saves_nothing(self):
        r = self.post([img_file('a.png')], description='')
        self.assertEqual(DamagePhoto.objects.count(), 0); self.assertEqual(r.status_code, 200)

    def test_edit_adds_photos_up_to_limit(self):
        d = AssetDamage.objects.create(asset=self.laptop, description='old')
        for i in range(MAX_PHOTOS_PER_REPORT - 1): DamagePhoto.objects.create(damage=d, image=b'x')
        url = reverse('ITAMS:module_update', args=['damages', d.pk])
        data = {'asset': self.laptop.pk, 'reported_date': '2026-12-01', 'description': 'old', 'status': 'Reported', 'reported_by': '', 'resolution': ''}
        self.client.post(url, {**data, 'photos': [img_file('a.png'), img_file('b.png')]})
        self.assertEqual(d.photos.count(), MAX_PHOTOS_PER_REPORT - 1)  # 2 more would exceed the limit: rejected
        self.client.post(url, {**data, 'photos': [img_file('a.png')]})
        self.assertEqual(d.photos.count(), MAX_PHOTOS_PER_REPORT)

    def test_read_only_user_cannot_use_it(self):
        User.objects.create_user('viewer', 'v@x.com', 'pw'); self.client.login(username='viewer', password='pw')
        self.post([img_file('a.png')])
        self.assertEqual(DamagePhoto.objects.count(), 0); self.assertFalse(AssetDamage.objects.filter(description='cracked screen').exists())
