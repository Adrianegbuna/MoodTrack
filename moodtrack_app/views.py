import json
import csv
from django.shortcuts import redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.models import User
from django.views.generic import (
    ListView, DetailView, CreateView, UpdateView, DeleteView, TemplateView, View)
from .models import (Post, Like, Dislike, Comment, UserProfile, Badge, UserBadge, 
    Report, DailySentiment, UserActivity)
from django.http import JsonResponse, HttpResponse
from users.models import Follow
from .forms import CommentForm, ReportForm
from django.urls import reverse, reverse_lazy
from django.views.generic.edit import FormMixin
from .ml_model import predict_sentiment
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from datetime import datetime, timedelta
from django.utils import timezone
from django.core.serializers.json import DjangoJSONEncoder
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
import logging

logger = logging.getLogger(__name__)

class CategoryPostView(ListView):
    model = Post
    template_name = 'moodtrack_app/home.html'
    context_object_name = "posts"
    paginate_by = 3
    def get_queryset(self):
        category = self.kwargs.get("category")
        if category == "all":
            return Post.objects.all().order_by("-created_at")
        return Post.objects.filter(category__iexact=category).order_by("-created_at")
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        posts_with_sentiment = []
        for post in context["posts"]:
            comments = post.comments.all()
            total = comments.count()
            sentiment_counts = {
                "joy": 0,
                "anger": 0,
                "sad": 0,
                "fear": 0,
                "surprise": 0,
                "neutral": 0,
                "disgust": 0,
                "excitement": 0,
                "relief": 0,
                "confusion": 0,
            }
            for comment in comments:
                if comment.sentiment in sentiment_counts:
                    sentiment_counts[comment.sentiment] += 1
            sentiment_percentages = {}
            for key in sentiment_counts:
                if total > 0:
                    sentiment_percentages[key] = round(
                        (sentiment_counts[key] / total) * 100
                    )
                else:
                    sentiment_percentages[key] = 0
            post.sentiment_data = sentiment_percentages
            post.total_comments = total
            posts_with_sentiment.append(post)
        context["posts"] = posts_with_sentiment
        context["categories"] = [
            ("all", "All posts", "home"),
            ("Political", "Politics", "political-posts"),
            ("Sports", "Sports", "sports-posts"),
            ("Nature", "Nature & wildlife", "nature-posts"),
            ("Food", "Food", "food-posts"),
        ]
        context["current_category"] = self.kwargs.get("category")
        return context

class UserPostListView(LoginRequiredMixin, ListView):
    model = Post
    template_name = 'moodtrack_app/user_posts.html'
    context_object_name = 'posts'
    paginate_by = 5
    def get_queryset(self):
        user = get_object_or_404(User, username=self.kwargs.get('username'))
        return Post.objects.filter(author=user).order_by('-created_at')
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile_user = get_object_or_404(User, username=self.kwargs.get('username'))
        is_following = False
        if self.request.user.is_authenticated and self.request.user != profile_user:
            is_following = Follow.objects.filter(
                follower=self.request.user,
                following=profile_user
            ).exists()
        context['profile_user'] = profile_user
        context['is_following'] = is_following
        context['followers_count'] = profile_user.followers.count()
        context['following_count'] = profile_user.following.count()
        return context

class PostCreateView(LoginRequiredMixin, CreateView):
    model = Post
    fields = ['category', 'title', 'content']
    def form_valid(self, form):
        form.instance.author = self.request.user
        return super().form_valid(form)

class PostUpdateView(LoginRequiredMixin, UserPassesTestMixin, UpdateView):
    model = Post
    fields = ['title', 'content']
    def form_valid(self, form):
        form.instance.author = self.request.user
        return super().form_valid(form)
    def test_func(self):
        post = self.get_object()
        return self.request.user == post.author

class PostDeleteView(LoginRequiredMixin, UserPassesTestMixin, DeleteView):
    model = Post
    success_url = reverse_lazy('home')
    def test_func(self):
        post = self.get_object()
        return self.request.user == post.author

class LikePostView(LoginRequiredMixin, View):
    def post(self, request, post_id, *args, **kwargs):
        post = get_object_or_404(Post, id=post_id)
        Dislike.objects.filter(user=request.user, post=post).delete()
        like, created = Like.objects.get_or_create(user=request.user, post=post)
        if not created:
            like.delete()
        data = {
            "likes": post.total_likes(),
            "dislikes": post.total_dislikes(),
        }
        return JsonResponse(data)

class DislikePostView(LoginRequiredMixin, View):
    def post(self, request, post_id, *args, **kwargs):
        post = get_object_or_404(Post, id=post_id)
        Like.objects.filter(user=request.user, post=post).delete()
        dislike, created = Dislike.objects.get_or_create(user=request.user, post=post)
        if not created:
            dislike.delete()
        data = {
            "likes": post.total_likes(),
            "dislikes": post.total_dislikes(),
        }
        return JsonResponse(data)

class LandingPageView(TemplateView):
    template_name = 'moodtrack_app/landingpage.html'

class AnalyticsView(ListView):
    model = Post
    template_name = 'moodtrack_app/analytics.html'
    context_object_name = 'posts'
    paginate_by = 5
    def get_queryset(self):
        return Post.objects.annotate(
            joy_count=Count('comments', filter=Q(comments__sentiment='joy')),
            anger_count=Count('comments', filter=Q(comments__sentiment='anger')),
            sad_count=Count('comments', filter=Q(comments__sentiment='sad')),
            fear_count=Count('comments', filter=Q(comments__sentiment='fear')),
            surprise_count=Count('comments', filter=Q(comments__sentiment='surprise')),
            neutral_count=Count('comments', filter=Q(comments__sentiment='neutral')),
            disgust_count=Count('comments', filter=Q(comments__sentiment='disgust')),
            excitement_count=Count('comments', filter=Q(comments__sentiment='excitement')),
            relief_count=Count('comments', filter=Q(comments__sentiment='relief')),
            confusion_count=Count('comments', filter=Q(comments__sentiment='confusion')),
            total_comments=Count('comments'),
        ).order_by('-created_at', '-pk')
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        qs = self.object_list
        context["rankings"] = {}
        for emotion, _ in Comment.SENTIMENT_CHOICES:
            field = f"{emotion}_count"
            leaders = qs.filter(**{field + "__gt": 0}).order_by("-" + field, "-pk")[:5]
            context["rankings"][emotion] = [
                (post, round(getattr(post, field) * 100 / post.total_comments))
                for post in leaders
            ]
        context["controversial_posts"] = qs.order_by("-total_comments", "-pk")[:5]
        return context

class SentimentTrendsView(LoginRequiredMixin, TemplateView):
    template_name = 'moodtrack_app/sentiment_trends.html'
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        days = {'7': 7, '30': 30, '90': 90}.get(self.request.GET.get('days'), 30)
        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=days - 1)
        daily_data = DailySentiment.objects.filter(
            date__range=[start_date, end_date],
            category__isnull=True
        ).order_by('date')
        dates = [d.date.strftime('%Y-%m-%d') for d in daily_data]
        emotions = ['joy', 'anger', 'sad', 'fear', 'surprise', 
                   'neutral', 'disgust', 'excitement', 'relief', 'confusion']
        datasets = {}
        for emotion in emotions:
            datasets[emotion] = [getattr(d, f'{emotion}_count') for d in daily_data]
        context['dates'] = json.dumps(dates)
        context['datasets'] = json.dumps(datasets)
        context['days'] = days
        categories = ['Political', 'Nature', 'Sports', 'Food']
        category_data = {}
        for cat in categories:
            cat_stats = DailySentiment.objects.filter(
                date__range=[start_date, end_date],
                category=cat
            ).aggregate(
                joy=Sum('joy_count', default=0),
                anger=Sum('anger_count', default=0),
                sad=Sum('sad_count', default=0)
            )
            category_data[cat] = cat_stats
        context['category_data'] = json.dumps(category_data)
        return context

class TrendingPostsView(ListView):
    model = Post
    template_name = 'moodtrack_app/trending.html'
    context_object_name = 'posts'
    paginate_by = 10
    def get_queryset(self):
        recent_posts = Post.objects.filter(
            created_at__gte=timezone.now() - timedelta(days=7)
        )
        for post in recent_posts:
            post.update_trending_score()
        timeframe = self.request.GET.get('timeframe', 'today')
        if timeframe == 'today':
            date_filter = timezone.now() - timedelta(days=1)
        elif timeframe == 'week':
            date_filter = timezone.now() - timedelta(days=7)
        elif timeframe == 'month':
            date_filter = timezone.now() - timedelta(days=30)
        else:
            date_filter = timezone.now() - timedelta(days=1)
        return Post.objects.filter(
            created_at__gte=date_filter
        ).order_by('-trending_score')
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['timeframe'] = self.request.GET.get('timeframe', 'today')
        for post in context['posts']:
            comments = post.comments.all()
            total = comments.count()
            if total > 0:
                joy_pct = (comments.filter(sentiment='joy').count() / total) * 100
                post.dominant_sentiment = 'joy' if joy_pct > 50 else 'mixed'
            else:
                post.dominant_sentiment = 'neutral'
        return context

class RandomPostView(View):
    def get(self, request, *args, **kwargs):
        post = Post.objects.order_by('?').first()
        if post:
            return redirect('post-detail', pk=post.pk)
        return redirect('home')

class RandomPostByCategoryView(View):
    def get(self, request, category, *args, **kwargs):
        post = Post.objects.filter(category__iexact=category).order_by('?').first()
        if post:
            return redirect('post-detail', pk=post.pk)
        return redirect('home')

class CommentReplyView(LoginRequiredMixin, View):
    def post(self, request, comment_id, *args, **kwargs):
        parent_comment = get_object_or_404(Comment, id=comment_id)
        form = CommentForm(request.POST)
        if form.is_valid():
            reply = form.save(commit=False)
            reply.post = parent_comment.post
            reply.author = request.user
            reply.parent = parent_comment
            save_comment(reply)
            notify_comment(reply)
            return redirect('post-detail', pk=parent_comment.post.id)
        return redirect('post-detail', pk=parent_comment.post.id)

class ReportCreateView(LoginRequiredMixin, View):
    @transaction.atomic
    def post(self, request, *args, **kwargs):
        form = ReportForm(request.POST)
        if form.is_valid():
            post_id = form.cleaned_data['post_id']
            comment_id = form.cleaned_data['comment_id']
            if post_id:
                get_object_or_404(Post.objects.select_for_update(), id=post_id)
            else:
                comment = get_object_or_404(Comment.objects.select_for_update(), id=comment_id)
                comment.is_reported = True
                comment.save(update_fields=['is_reported'])
            existing = Report.objects.filter(
                reporter=request.user, post_id=post_id, comment_id=comment_id, resolved=False
            )
            if not existing.exists():
                report = form.save(commit=False)
                report.reporter = request.user
                report.post_id = post_id
                report.comment_id = comment_id
                report.save()
            if 'text/html' in request.headers.get('Accept', ''):
                messages.success(request, 'Report submitted successfully')
                return redirect('post-detail', pk=post_id or comment.post_id)
            return JsonResponse({'success': True, 'message': 'Report submitted successfully'})
        return JsonResponse({'success': False, 'errors': form.errors}, status=400)

class ExportAnalyticsView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        export_type = request.GET.get('type', 'csv')
        data_type = request.GET.get('data', 'sentiment')
        if data_type not in ('sentiment', 'user_activity'):
            return HttpResponse("Invalid data type", status=400)
        if export_type == 'csv':
            return self.export_csv(data_type)
        elif export_type == 'json':
            return self.export_json(data_type)
        return HttpResponse("Invalid export type", status=400)
    def export_csv(self, data_type):
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{data_type}_export.csv"'
        writer = csv.writer(response)
        if data_type == 'sentiment':
            writer.writerow(['Date', 'Joy', 'Anger', 'Sad', 'Fear', 'Surprise', 
                           'Neutral', 'Disgust', 'Excitement', 'Relief', 'Confusion'])
            data = DailySentiment.objects.all().order_by('-date')
            for entry in data:
                writer.writerow([
                    entry.date, entry.joy_count, entry.anger_count, entry.sad_count,
                    entry.fear_count, entry.surprise_count, entry.neutral_count,
                    entry.disgust_count, entry.excitement_count, entry.relief_count,
                    entry.confusion_count
                ])
        elif data_type == 'user_activity':
            writer.writerow(['User', 'Date', 'Activity Type', 'Count'])
            activities = UserActivity.objects.all().order_by('-date')
            for activity in activities:
                writer.writerow([
                    activity.user.username, activity.date, 
                    activity.activity_type, activity.count
                ])
        return response
    def export_json(self, data_type):
        response = HttpResponse(content_type='application/json')
        response['Content-Disposition'] = f'attachment; filename="{data_type}_export.json"'
        if data_type == 'sentiment':
            data = list(DailySentiment.objects.values().order_by('-date'))
        elif data_type == 'user_activity':
            data = list(UserActivity.objects.values('user__username', 'date', 
                                                   'activity_type', 'count').order_by('-date'))
        response.write(json.dumps(data, cls=DjangoJSONEncoder))
        return response

class BadgesView(LoginRequiredMixin, ListView):
    model = Badge
    template_name = 'moodtrack_app/badges.html'
    context_object_name = 'badges'
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        user_badge_ids = UserBadge.objects.filter(user=user).values_list('badge_id', flat=True)
        context['earned_badges'] = Badge.objects.filter(id__in=user_badge_ids)
        context['unearned_badges'] = Badge.objects.exclude(id__in=user_badge_ids)
        context['user_points'] = user.profile_stats.points if hasattr(user, 'profile_stats') else 0
        return context

class PostDetailView(LoginRequiredMixin, FormMixin, DetailView):
    model = Post
    template_name = "moodtrack_app/post_detail.html"
    context_object_name = "post"
    form_class = CommentForm
    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        Post.objects.filter(pk=self.object.pk).update(views_count=F('views_count') + 1)
        UserActivity.objects.get_or_create(
            user=request.user,
            date=timezone.now().date(),
            activity_type='login'
        )
        return super().get(request, *args, **kwargs)
    def get_success_url(self):
        return reverse("post-detail", kwargs={"pk": self.object.pk})
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["comments"] = self.object.comments.filter(parent__isnull=True)
        context['report_form'] = ReportForm(initial={'post_id': self.object.pk})
        return context
    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields['parent'].queryset = self.object.comments.all()
        return form
    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = self.get_form()
        if form.is_valid():
            comment = form.save(commit=False)
            comment.post = self.object
            comment.author = request.user
            save_comment(comment)
            notify_comment(comment)
            return redirect(self.get_success_url())
        else:
            return self.form_invalid(form)


def save_comment(comment):
    comment.sentiment = predict_sentiment(comment.content)
    field = f'{comment.sentiment}_count'
    with transaction.atomic():
        comment.save()
        today = comment.created_at.date()
        activity, created = UserActivity.objects.get_or_create(
            user=comment.author, date=today, activity_type='comment'
        )
        if not created:
            UserActivity.objects.filter(pk=activity.pk).update(count=F('count') + 1)
        for category in (None, comment.post.category):
            stats, _ = DailySentiment.objects.get_or_create(date=today, category=category)
            DailySentiment.objects.filter(pk=stats.pk).update(
                total_comments=F('total_comments') + 1, **{field: F(field) + 1}
            )


def notify_comment(comment):
    try:
        async_to_sync(get_channel_layer().group_send)(
            f"post_{comment.post_id}",
            {
                'type': 'update_post',
                'message_type': 'new_reply' if comment.parent_id else 'new_comment',
                'data': {'comments_count': comment.post.comments.count()},
            },
        )
    except Exception:
        logger.exception("Could not broadcast comment %s", comment.pk)
