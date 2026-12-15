from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.test import TestCase
from django.urls import reverse
from django.utils.http import urlsafe_base64_encode


class AccountTests(TestCase):
    def test_missing_media_and_profile(self):
        with TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=folder):
            user = User.objects.create_user('reader')
            user.profile.delete()
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('profile')).status_code, 200)

    def test_password_reset(self):
        user = User.objects.create_user('reader')
        uid = urlsafe_base64_encode(str(user.pk).encode())
        url = reverse('password_reset_confirm', args=[uid, default_token_generator.make_token(user)])
        form = self.client.get(url)
        password = 'Test-reset-9841!'
        response = self.client.post(form.url, {'new_password1': password, 'new_password2': password})
        self.assertRedirects(response, reverse('password_reset_complete'))
        user.refresh_from_db()
        self.assertTrue(user.check_password(password))
        self.assertContains(self.client.get(url), 'invalid or has expired')

    def test_photo_upload_and_display_without_debug(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        with TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=folder, DEBUG=False):
            user = User.objects.create_user('reader')
            self.client.force_login(user)
            url = reverse('profile-photo', args=[user.pk])
            self.assertEqual(self.client.get(url).status_code, 404)
            photo = BytesIO()
            Image.new('RGB', (800, 400), 'blue').save(photo, 'PNG')
            response = self.client.post(reverse('profile'), {
                'username': user.username, 'email': 'reader@example.org',
                'image': SimpleUploadedFile('test.png', photo.getvalue(), 'image/png')
            })
            self.assertRedirects(response, reverse('profile'))
            self.assertContains(self.client.get(reverse('profile')), f'src="{url}"')
            result = self.client.get(url)
            self.assertEqual(result['Content-Type'], 'image/png')
            with Image.open(BytesIO(b''.join(result.streaming_content))) as saved:
                self.assertEqual(saved.size, (300, 150))
                self.assertEqual(saved.getpixel((0, 0)), (0, 0, 255))

    def test_public_pages(self):
        for name in ('landing-page', 'register', 'login', 'home', 'analytics', 'trending',
                     'password_reset', 'password_reset_done', 'password_reset_complete'):
            with self.subTest(name=name):
                self.assertContains(self.client.get(reverse(name)), 'studio.css')
