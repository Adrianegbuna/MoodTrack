import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Badge, Comment, DailySentiment, Post, Report, UserActivity
from .utils import get_sentiment_insights


class PostTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('reader')
        self.client.force_login(self.user)
        self.post = Post.objects.create(author=self.user, title='Lunch', content='Soup', category='Food')

    def test_pages(self):
        for name in ('home', 'analytics', 'trending', 'profile', 'badges', 'post-create'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertContains(self.client.get(self.post.get_absolute_url()), 'name="post_id"')

    @patch('moodtrack_app.ml_model.model.predict', return_value=['sadness'])
    def test_comment_and_reply_totals(self, predict):
        Badge.objects.create(name='Invalid', condition='points_many')
        self.client.post(self.post.get_absolute_url(), {'content': 'Oh no'})
        parent = Comment.objects.get()
        self.assertEqual(parent.sentiment, 'sad')
        self.client.post(reverse('comment-reply', args=[parent.pk]), {'content': 'Me too'})
        self.assertEqual(parent.replies.count(), 1)
        self.assertEqual(UserActivity.objects.get(activity_type='comment').count, 2)
        self.assertEqual(DailySentiment.objects.get(category=None).sad_count, 2)
        self.assertEqual(get_sentiment_insights(self.user)['total_comments'], 2)
        response = self.client.get(reverse('sentiment-trends'), {'days': 'invalid'})
        self.assertEqual(response.context['days'], 30)
        self.assertEqual(json.loads(response.context['category_data'])['Food'], {'joy': 0, 'anger': 0, 'sad': 2})

    def test_cross_post_reply(self):
        other = Post.objects.create(author=self.user, title='Other')
        parent = Comment.objects.create(post=other, author=self.user, content='Hello')
        response = self.client.post(self.post.get_absolute_url(), {'parent': parent.pk, 'content': 'Reply'})
        self.assertIn('parent', response.context['form'].errors)
        self.assertFalse(self.post.comments.exists())

    def test_reports(self):
        url = reverse('create-report')
        for target in ({}, {'post_id': 'abc'}, {'post_id': 1, 'comment_id': 1}):
            self.assertEqual(self.client.post(url, {'report_type': 'spam', **target}).status_code, 400)
        for _ in range(2):
            self.assertTrue(self.client.post(url, {'report_type': 'spam', 'post_id': self.post.pk}).json()['success'])
        self.assertEqual(Report.objects.get().post, self.post)

    def test_export_options(self):
        for fmt in ('csv', 'json'):
            url = reverse('export-analytics')
            self.assertEqual(self.client.get(url, {'type': fmt, 'data': 'invalid'}).status_code, 400)
            self.assertEqual(self.client.get(url, {'type': fmt}).status_code, 200)

    def test_comment_report_returns_to_post(self):
        comment = Comment.objects.create(post=self.post, author=self.user, content='Example')
        response = self.client.post(reverse('create-report'), {
            'report_type': 'spam', 'comment_id': comment.pk
        }, HTTP_ACCEPT='text/html')
        self.assertRedirects(response, self.post.get_absolute_url())
        comment.refresh_from_db()
        self.assertTrue(comment.is_reported)

    def test_real_prediction_matches_database_choices(self):
        from .ml_model import predict_sentiment
        self.assertIn(predict_sentiment('I feel sad today'), dict(Comment.SENTIMENT_CHOICES))

    def test_author_pages_and_thread(self):
        parent = Comment.objects.create(post=self.post, author=self.user, content='Hello', sentiment='joy')
        Comment.objects.create(post=self.post, author=self.user, parent=parent, content='Reply here')
        for route, value in [('user-posts', self.user.username), ('post-detail', self.post.pk),
                             ('post-update', self.post.pk), ('post-delete', self.post.pk)]:
            with self.subTest(route=route):
                response = self.client.get(reverse(route, args=[value]))
                self.assertContains(response, reverse('profile-photo', args=[self.user.pk]))
        self.assertContains(self.client.get(self.post.get_absolute_url()), 'Reply here')
        self.assertContains(self.client.get(reverse('analytics')), '50%')
        self.assertContains(self.client.get(reverse('food-posts')), 'Lunch')
