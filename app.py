import os
import re
import shutil
import subprocess
from datetime import timedelta, datetime
from functools import wraps
from uuid import uuid4

from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, jsonify, send_file, Response, stream_with_context
from flask_mysqldb import MySQL
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'cambia-esta-clave-en-produccion')

app.config['MYSQL_HOST'] = os.getenv('MYSQL_HOST', 'localhost')
app.config['MYSQL_USER'] = os.getenv('MYSQL_USER', 'root')
app.config['MYSQL_PASSWORD'] = os.getenv('MYSQL_PASSWORD', '')
app.config['MYSQL_DB'] = os.getenv('MYSQL_DB', 'veyra_db')
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'
app.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024 * 1024
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.getenv('SESSION_COOKIE_SECURE', '0') == '1'

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
POSTER_DIR = os.path.join(BASE_DIR, 'static', 'uploads', 'posters')
BACKDROP_DIR = os.path.join(BASE_DIR, 'static', 'uploads', 'backdrops')
VIDEO_DIR = os.path.join(BASE_DIR, 'private_videos')
LEGACY_VIDEO_DIR = os.path.join(BASE_DIR, 'static', 'uploads', 'videos')
THUMB_DIR = os.path.join(BASE_DIR, 'static', 'uploads', 'thumbnails')
PROFILE_DIR = os.path.join(BASE_DIR, 'static', 'uploads', 'profiles')
SUBTITLE_DIR = os.path.join(BASE_DIR, 'private_subtitles')
BACKUP_DIR = os.path.join(BASE_DIR, 'backups')
TRAILER_DIR = os.path.join(BASE_DIR, 'private_trailers')
COLLECTION_DIR = os.path.join(BASE_DIR, 'static', 'uploads', 'collections')
for folder in (POSTER_DIR, BACKDROP_DIR, VIDEO_DIR, THUMB_DIR, PROFILE_DIR, SUBTITLE_DIR, BACKUP_DIR, TRAILER_DIR, COLLECTION_DIR):
    os.makedirs(folder, exist_ok=True)

mysql = MySQL(app)
IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}
VIDEO_EXTENSIONS = {'mp4', 'webm', 'm4v'}
SUBTITLE_EXTENSIONS = {'vtt'}
DRIVE_SCOPES = ['https://www.googleapis.com/auth/drive.readonly']

CONTENT_STATUSES = {'draft', 'published', 'hidden', 'upcoming'}

PROFILE_LANGUAGES = {'es': 'Español', 'en': 'English', 'de': 'Deutsch', 'pl': 'Polski'}

SUBTITLE_SIZES = {'small', 'medium', 'large'}


PROFILE_COLORS = ['violet', 'blue', 'green', 'orange', 'pink', 'red']
def extract_drive_file_id(value):
    value=(value or '').strip()
    if not value:
        return None
    for pattern in (r'/file/d/([A-Za-z0-9_-]+)', r'/d/([A-Za-z0-9_-]+)', r'[?&]id=([A-Za-z0-9_-]+)'):
        match=re.search(pattern,value)
        if match:
            return match.group(1)
    if re.fullmatch(r'[A-Za-z0-9_-]{10,}',value):
        return value
    return None

def drive_preview_url(file_id):
    return f'https://drive.google.com/file/d/{file_id}/preview'

def has_video_source(row,prefix='video'):
    if not row:
        return False
    storage=row.get(f'{prefix}_storage') or 'local'
    if storage=='drive':
        return bool(row.get(f'{prefix}_drive_file_id'))
    return bool(row.get(f'{prefix}_filename'))


def current_profile():
    if not session.get('profile_id') or not session.get('user_id'): return None
    return query_one('SELECT * FROM profiles WHERE id=%s AND user_id=%s',(session['profile_id'],session['user_id']))


def is_admin():
    return session.get('role') == 'admin'


def resolve_video_path(filename):
    if not filename or os.path.basename(filename) != filename:
        return None
    for folder in (VIDEO_DIR, LEGACY_VIDEO_DIR):
        candidate = os.path.realpath(os.path.join(folder, filename))
        base = os.path.realpath(folder)
        if os.path.commonpath([candidate, base]) == base and os.path.isfile(candidate):
            return candidate
    return None


def protected_video_response(filename):
    path = resolve_video_path(filename)
    if not path:
        abort(404)
    response = send_file(path, conditional=True, max_age=0)
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['Pragma'] = 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Accept-Ranges'] = 'bytes'
    return response


def protected_subtitle_response(filename):
    if not filename or os.path.basename(filename) != filename:
        abort(404)
    path = os.path.realpath(os.path.join(SUBTITLE_DIR, filename))
    base = os.path.realpath(SUBTITLE_DIR)
    if os.path.commonpath([path, base]) != base or not os.path.isfile(path):
        abort(404)
    response = send_file(path, mimetype='text/vtt; charset=utf-8', conditional=True, max_age=0)
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


def get_subtitle_tracks(content_id, episode_id=None):
    if episode_id:
        return query_all('SELECT * FROM subtitle_tracks WHERE content_id=%s AND episode_id=%s ORDER BY is_default DESC, language_name', (content_id, episode_id))
    return query_all('SELECT * FROM subtitle_tracks WHERE content_id=%s AND episode_id IS NULL ORDER BY is_default DESC, language_name', (content_id,))


def protected_trailer_response(filename):
    if not filename or os.path.basename(filename) != filename: abort(404)
    path=os.path.realpath(os.path.join(TRAILER_DIR, filename)); base=os.path.realpath(TRAILER_DIR)
    if os.path.commonpath([path,base]) != base or not os.path.isfile(path): abort(404)
    response=send_file(path,conditional=True,max_age=0)
    response.headers['Cache-Control']='private, no-store'; response.headers['Accept-Ranges']='bytes'; response.headers['X-Content-Type-Options']='nosniff'
    return response


def make_slug(value):
    value=(value or '').strip().lower()
    value=re.sub(r'[^a-z0-9áéíóúüñ -]','',value).translate(str.maketrans('áéíóúüñ','aeiouun'))
    return re.sub(r'[\s-]+','-',value).strip('-') or uuid4().hex[:10]


def get_home_collections():
    cols=query_all("SELECT * FROM collections WHERE is_visible=1 AND is_home_featured=1 ORDER BY sort_order,title")
    for col in cols:
        col['items']=query_all("SELECT c.* FROM collection_items ci JOIN content c ON c.id=ci.content_id WHERE ci.collection_id=%s AND c.status IN ('published','upcoming') ORDER BY ci.sort_order,c.title LIMIT 14",(col['id'],))
    return cols


def find_mysqldump():
    configured = os.getenv('MYSQLDUMP_BIN', '').strip()
    candidates = [configured] if configured else []
    found = shutil.which('mysqldump')
    if found:
        candidates.append(found)
    candidates += [r'C:\xampp\mysql\bin\mysqldump.exe', '/usr/bin/mysqldump', '/usr/local/bin/mysqldump']
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def backup_files():
    rows=[]
    for name in sorted(os.listdir(BACKUP_DIR), reverse=True):
        if not re.fullmatch(r'veyra_[0-9]{8}_[0-9]{6}\.sql', name):
            continue
        path=os.path.join(BACKUP_DIR,name)
        if os.path.isfile(path):
            stat=os.stat(path)
            rows.append({'name':name,'size':stat.st_size,'created_at':datetime.fromtimestamp(stat.st_mtime)})
    return rows


def allowed(filename, extensions):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in extensions


def save_upload(file_storage, folder, extensions):
    if not file_storage or not file_storage.filename or not allowed(file_storage.filename, extensions):
        return None
    ext = file_storage.filename.rsplit('.', 1)[1].lower()
    filename = f'{uuid4().hex}.{ext}'
    file_storage.save(os.path.join(folder, filename))
    return filename


def query_all(sql, params=()):
    cur = mysql.connection.cursor()
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    return rows


def query_one(sql, params=()):
    cur = mysql.connection.cursor()
    cur.execute(sql, params)
    row = cur.fetchone()
    cur.close()
    return row


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if 'user_id' not in session:
            flash('Inicia sesión para continuar.', 'warning')
            return redirect(url_for('login'))
        return view(*args, **kwargs)
    return wrapped


def profile_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        profile_id = session.get('profile_id')
        if not profile_id:
            return redirect(url_for('profiles'))
        profile = query_one('SELECT * FROM profiles WHERE id=%s AND user_id=%s', (profile_id, session['user_id']))
        if not profile:
            session.pop('profile_id', None)
            return redirect(url_for('profiles'))
        if profile.get('pin_hash') and session.get('profile_pin_unlocked') != profile_id:
            session.pop('profile_id', None); session.pop('profile_name', None)
            return redirect(url_for('profiles'))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') != 'admin':
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def ensure_default_profile(user_id, name):
    profile = query_one('SELECT * FROM profiles WHERE user_id=%s ORDER BY id LIMIT 1', (user_id,))
    if profile:
        return profile
    cur = mysql.connection.cursor()
    cur.execute('INSERT INTO profiles (user_id,name,avatar_color) VALUES (%s,%s,%s)', (user_id, name[:40], 'violet'))
    mysql.connection.commit()
    profile_id = cur.lastrowid
    cur.close()
    return query_one('SELECT * FROM profiles WHERE id=%s', (profile_id,))


@app.before_request
def enforce_login_and_private_media():
    # Bloquea cualquier intento de acceder directamente a los vídeos antiguos.
    if request.path.startswith('/static/uploads/videos/'):
        abort(404)

    public_endpoints = {'login', 'register', 'static'}
    if request.endpoint in public_endpoints or request.endpoint is None:
        return None
    if 'user_id' not in session:
        return redirect(url_for('login', next=request.path))

    # Registra actividad del perfil activo sin escribir más de una vez cada 5 minutos.
    if session.get('profile_id'):
        cur = mysql.connection.cursor()
        cur.execute('''UPDATE profiles SET last_activity_at=CURRENT_TIMESTAMP
                       WHERE id=%s AND user_id=%s
                       AND (last_activity_at IS NULL OR last_activity_at < DATE_SUB(CURRENT_TIMESTAMP, INTERVAL 5 MINUTE))''',
                    (session['profile_id'], session['user_id']))
        mysql.connection.commit()
        cur.close()
    return None


@app.context_processor
def inject_profile():
    active = None
    unread_notifications = 0
    if session.get('profile_id') and session.get('user_id'):
        active = query_one('SELECT * FROM profiles WHERE id=%s AND user_id=%s', (session['profile_id'], session['user_id']))
    if session.get('user_id'):
        row = query_one('SELECT COUNT(*) total FROM notifications WHERE user_id=%s AND is_read=0', (session['user_id'],))
        unread_notifications = row['total'] if row else 0
    return {'active_profile': active, 'unread_notifications': unread_notifications}


def get_continue_watching(profile_id):
    rows = query_all('''
        SELECT pp.*, c.title, c.content_type, c.poster_filename, c.backdrop_filename,
               e.title AS episode_title, e.season_number, e.episode_number, e.thumbnail_filename
        FROM playback_progress pp
        JOIN content c ON c.id=pp.content_id
        LEFT JOIN episodes e ON e.id=pp.episode_id
        WHERE pp.profile_id=%s AND pp.completed=0 AND pp.position_seconds >= 10 AND c.status='published'
        ORDER BY pp.updated_at DESC
        LIMIT 12
    ''', (profile_id,))
    for row in rows:
        duration = float(row.get('duration_seconds') or 0)
        position = float(row.get('position_seconds') or 0)
        row['progress_percent'] = min(100, max(0, (position / duration * 100) if duration else 0))
        if row.get('episode_id'):
            row['resume_url'] = url_for('watch_episode', episode_id=row['episode_id'])
            row['subtitle'] = f"T{row['season_number']} · E{row['episode_number']} · {row['episode_title']}"
        else:
            row['resume_url'] = url_for('watch_content', content_id=row['content_id'])
            row['subtitle'] = 'Película'
    return rows


def get_genres():
    return query_all('SELECT * FROM genres ORDER BY name')


def get_content_genres(content_id):
    return query_all("""SELECT g.* FROM genres g JOIN content_genres cg ON cg.genre_id=g.id
                        WHERE cg.content_id=%s ORDER BY g.name""", (content_id,))


def sync_content_genres(content_id, genre_ids):
    ids=[]
    for raw in genre_ids:
        try: ids.append(int(raw))
        except (TypeError,ValueError): pass
    cur=mysql.connection.cursor()
    cur.execute('DELETE FROM content_genres WHERE content_id=%s',(content_id,))
    if ids:
        cur.executemany('INSERT IGNORE INTO content_genres (content_id,genre_id) VALUES (%s,%s)',[(content_id,g) for g in ids])
        placeholders=','.join(['%s']*len(ids))
        cur.execute(f'SELECT name FROM genres WHERE id IN ({placeholders}) ORDER BY name',tuple(ids))
        names=[r['name'] for r in cur.fetchall()]
        cur.execute('UPDATE content SET genres=%s WHERE id=%s',(', '.join(names),content_id))
    else:
        cur.execute('UPDATE content SET genres=%s WHERE id=%s',('',content_id))
    mysql.connection.commit(); cur.close()


def rating_summary(content_id):
    return query_one('SELECT ROUND(AVG(score),1) AS average, COUNT(*) AS total FROM ratings WHERE content_id=%s',(content_id,))


def create_notification_for_user(user_id, title, message, notification_type='info', action_url=None):
    if action_url and not action_url.startswith('/'):
        action_url = None
    cur = mysql.connection.cursor()
    cur.execute('''INSERT INTO notifications (user_id,title,message,notification_type,action_url)
                   VALUES (%s,%s,%s,%s,%s)''',
                (user_id, title[:180], message[:500], notification_type[:30], action_url))
    mysql.connection.commit()
    cur.close()


def broadcast_notification(title, message, notification_type='info', action_url=None, exclude_user_id=None):
    if action_url and not action_url.startswith('/'):
        action_url = None
    users = query_all('SELECT id FROM users' + (' WHERE id<>%s' if exclude_user_id else ''),
                      (exclude_user_id,) if exclude_user_id else ())
    if not users:
        return
    cur = mysql.connection.cursor()
    cur.executemany('''INSERT INTO notifications (user_id,title,message,notification_type,action_url)
                       VALUES (%s,%s,%s,%s,%s)''',
                    [(u['id'], title[:180], message[:500], notification_type[:30], action_url) for u in users])
    mysql.connection.commit()
    cur.close()


@app.route('/')
def index():
    featured = query_one("SELECT * FROM content WHERE is_featured=1 AND status='published' ORDER BY updated_at DESC LIMIT 1")
    if not featured:
        featured = query_one("SELECT * FROM content WHERE status='published' ORDER BY created_at DESC LIMIT 1")
    latest = query_all("SELECT * FROM content WHERE status='published' ORDER BY created_at DESC LIMIT 12")
    movies = query_all("SELECT * FROM content WHERE content_type='movie' AND status='published' ORDER BY created_at DESC LIMIT 12")
    series_items = query_all("SELECT * FROM content WHERE content_type='series' AND status='published' ORDER BY created_at DESC LIMIT 12")
    upcoming_items = query_all("SELECT * FROM content WHERE status='upcoming' ORDER BY COALESCE(premiere_at,'9999-12-31'), created_at DESC LIMIT 12")
    continue_watching = get_continue_watching(session['profile_id']) if session.get('profile_id') else []
    return render_template('index.html', featured=featured, latest=latest, movies=movies, series=series_items,
                           upcoming_items=upcoming_items, continue_watching=continue_watching, home_collections=get_home_collections())


@app.route('/proximamente')
@profile_required
def upcoming():
    items=query_all("SELECT * FROM content WHERE status='upcoming' ORDER BY COALESCE(premiere_at,'9999-12-31'), title")
    return render_template('upcoming.html', items=items)


@app.route('/colecciones')
@profile_required
def collections():
    rows=query_all('SELECT * FROM collections WHERE is_visible=1 ORDER BY sort_order,title')
    for row in rows:
        row['count']=query_one("SELECT COUNT(*) total FROM collection_items ci JOIN content c ON c.id=ci.content_id WHERE ci.collection_id=%s AND c.status IN ('published','upcoming')",(row['id'],))['total']
    return render_template('collections.html',collections=rows)

@app.route('/coleccion/<slug>')
@profile_required
def collection_detail(slug):
    col=query_one('SELECT * FROM collections WHERE slug=%s AND is_visible=1',(slug,))
    if not col: abort(404)
    items=query_all("SELECT c.* FROM collection_items ci JOIN content c ON c.id=ci.content_id WHERE ci.collection_id=%s AND c.status IN ('published','upcoming') ORDER BY ci.sort_order,c.title",(col['id'],))
    return render_template('collection_detail.html',collection=col,items=items)

@app.route('/peliculas')
def movies():
    items=query_all("SELECT * FROM content WHERE content_type='movie' AND status='published' ORDER BY title")
    return render_template('catalog.html', title='Películas', items=items)


@app.route('/series')
def series():
    items=query_all("SELECT * FROM content WHERE content_type='series' AND status='published' ORDER BY title")
    return render_template('catalog.html', title='Series', items=items)


@app.route('/buscar')
def search():
    q=request.args.get('q','').strip(); content_type=request.args.get('type','').strip()
    genre_id=request.args.get('genre','').strip(); year_from=request.args.get('year_from','').strip(); year_to=request.args.get('year_to','').strip()
    sort=request.args.get('sort','title').strip(); min_rating=request.args.get('min_rating','').strip()
    where=["c.status='published'"]; params=[]
    if q:
        like=f'%{q}%'; where.append('(c.title LIKE %s OR c.description LIKE %s OR c.director LIKE %s OR c.cast_members LIKE %s OR c.country LIKE %s)'); params += [like]*5
    if content_type in {'movie','series'}: where.append('c.content_type=%s'); params.append(content_type)
    if genre_id.isdigit(): where.append('EXISTS(SELECT 1 FROM content_genres cg2 WHERE cg2.content_id=c.id AND cg2.genre_id=%s)'); params.append(int(genre_id))
    if year_from.isdigit(): where.append('c.year >= %s'); params.append(int(year_from))
    if year_to.isdigit(): where.append('c.year <= %s'); params.append(int(year_to))
    if min_rating in {'1','2','3','4','5'}: where.append('COALESCE((SELECT AVG(r2.score) FROM ratings r2 WHERE r2.content_id=c.id),0) >= %s'); params.append(int(min_rating))
    orders={'title':'c.title ASC','newest':'c.created_at DESC','year_desc':'c.year DESC,c.title','rating':'rating_average DESC,rating_count DESC,c.title'}
    order=orders.get(sort,orders['title'])
    sql=f"""SELECT c.*, ROUND(AVG(r.score),1) AS rating_average, COUNT(r.id) AS rating_count
            FROM content c LEFT JOIN ratings r ON r.content_id=c.id
            WHERE {' AND '.join(where)} GROUP BY c.id ORDER BY {order}"""
    items=query_all(sql,tuple(params))
    return render_template('catalog.html', title='Buscar en Veyra', items=items, query=q, advanced_search=True,
                           genres=get_genres(), filters={'type':content_type,'genre':genre_id,'year_from':year_from,'year_to':year_to,'sort':sort,'min_rating':min_rating})


@app.route('/contenido/<int:content_id>')
def content_detail(content_id):
    item = query_one('SELECT * FROM content WHERE id=%s', (content_id,))
    if not item or (item.get('status') not in {'published','upcoming'} and not is_admin()):
        abort(404)

    seasons = []
    if item['content_type'] == 'series':
        seasons = query_all('SELECT * FROM seasons WHERE content_id=%s ORDER BY season_number', (content_id,))
        episodes = query_all('SELECT * FROM episodes WHERE content_id=%s ORDER BY season_number,episode_number', (content_id,))
        by_season = {}
        for ep in episodes:
            by_season.setdefault(ep['season_number'], []).append(ep)
        season_numbers = sorted(set(by_season.keys()) | {s['season_number'] for s in seasons})
        season_map = {s['season_number']: s for s in seasons}
        seasons = [
            {'number': n, 'info': season_map.get(n), 'episodes': by_season.get(n, [])}
            for n in season_numbers
        ]

    in_list = False
    resume = None
    profile_id = session.get('profile_id')
    if profile_id:
        in_list = bool(query_one('SELECT id FROM my_list WHERE profile_id=%s AND content_id=%s', (profile_id, content_id)))
        resume = query_one('''SELECT pp.*, e.title AS episode_title, e.season_number, e.episode_number
                              FROM playback_progress pp LEFT JOIN episodes e ON e.id=pp.episode_id
                              WHERE pp.profile_id=%s AND pp.content_id=%s AND pp.completed=0
                              ORDER BY pp.updated_at DESC LIMIT 1''', (profile_id, content_id))
    item_genres=get_content_genres(content_id)
    rating=rating_summary(content_id)
    my_rating=None
    if profile_id:
        own=query_one('SELECT score FROM ratings WHERE profile_id=%s AND content_id=%s',(profile_id,content_id))
        my_rating=own['score'] if own else None
    content_collections=query_all('SELECT co.* FROM collections co JOIN collection_items ci ON ci.collection_id=co.id WHERE ci.content_id=%s AND co.is_visible=1 ORDER BY co.title',(content_id,))
    return render_template('detail.html', item=item, seasons=seasons, in_list=in_list, resume=resume, item_genres=item_genres, rating=rating, my_rating=my_rating, content_collections=content_collections)


@app.route('/ver/contenido/<int:content_id>')
@profile_required
def watch_content(content_id):
    item = query_one("SELECT * FROM content WHERE id=%s AND content_type='movie'", (content_id,))
    if not item or not has_video_source(item, 'video') or (item.get('status') != 'published' and not is_admin()):
        abort(404)
    progress = query_one('SELECT * FROM playback_progress WHERE profile_id=%s AND content_id=%s AND episode_id IS NULL',
                         (session['profile_id'], content_id))
    tracks=get_subtitle_tracks(content_id)
    drive_preview = drive_preview_url(item['video_drive_file_id']) if (item.get('video_storage') or 'local')=='drive' else None
    return render_template('watch.html', title=item['title'], item=item, episode=None, next_episode=None, subtitles=tracks,
                           drive_preview_url=drive_preview,
                           start_position=float(progress['position_seconds']) if progress else 0)


@app.route('/ver/episodio/<int:episode_id>')
@profile_required
def watch_episode(episode_id):
    episode = query_one('''
        SELECT e.*, c.title AS series_title, c.id AS content_id, c.status AS content_status, c.age_rating AS age_rating
        FROM episodes e JOIN content c ON c.id=e.content_id
        WHERE e.id=%s
    ''', (episode_id,))
    if not episode or not has_video_source(episode, 'video') or (episode.get('content_status') != 'published' and not is_admin()):
        abort(404)
    progress = query_one('SELECT * FROM playback_progress WHERE profile_id=%s AND episode_id=%s',
                         (session['profile_id'], episode_id))
    next_episode = query_one('''
        SELECT e.* FROM episodes e
        WHERE e.content_id=%s AND (e.season_number > %s OR (e.season_number=%s AND e.episode_number>%s))
        ORDER BY e.season_number, e.episode_number LIMIT 1
    ''', (episode['content_id'], episode['season_number'], episode['season_number'], episode['episode_number']))
    tracks=get_subtitle_tracks(episode['content_id'], episode_id)
    drive_preview = drive_preview_url(episode['video_drive_file_id']) if (episode.get('video_storage') or 'local')=='drive' else None
    return render_template('watch.html', title=f"{episode['series_title']} - {episode['title']}", item=None, episode=episode,
                           next_episode=next_episode, subtitles=tracks, drive_preview_url=drive_preview,
                           start_position=float(progress['position_seconds']) if progress else 0)


@app.route('/contenido/<int:content_id>/trailer')
@profile_required
def trailer(content_id):
    item=query_one('SELECT * FROM content WHERE id=%s',(content_id,))
    if not item or not has_video_source(item, 'trailer') or (item.get('status') not in {'published','upcoming'} and not is_admin()):
        abort(404)
    drive_preview = drive_preview_url(item['trailer_drive_file_id']) if (item.get('trailer_storage') or 'local')=='drive' else None
    return render_template('trailer.html',item=item,drive_preview_url=drive_preview)

@app.route('/media/trailer/<int:content_id>')
@profile_required
def stream_trailer(content_id):
    item=query_one('SELECT trailer_filename,trailer_storage,trailer_drive_file_id,status FROM content WHERE id=%s',(content_id,))
    if not item or not has_video_source(item, 'trailer') or (item.get('status') not in {'published','upcoming'} and not is_admin()):
        abort(404)
    if (item.get('trailer_storage') or 'local') == 'drive':
        return redirect(drive_preview_url(item['trailer_drive_file_id']))
    return protected_trailer_response(item['trailer_filename'])

@app.route('/media/contenido/<int:content_id>')
@profile_required
def stream_content_video(content_id):
    item = query_one("SELECT id,video_filename,video_storage,video_drive_file_id,status FROM content WHERE id=%s AND content_type='movie'", (content_id,))
    if not item or not has_video_source(item, 'video') or (item['status'] != 'published' and not is_admin()):
        abort(404)
    if (item.get('video_storage') or 'local') == 'drive':
        return redirect(drive_preview_url(item['video_drive_file_id']))
    return protected_video_response(item['video_filename'])

@app.route('/media/episodio/<int:episode_id>')
@profile_required
def stream_episode_video(episode_id):
    episode = query_one("SELECT e.video_filename,e.video_storage,e.video_drive_file_id,c.status FROM episodes e JOIN content c ON c.id=e.content_id WHERE e.id=%s", (episode_id,))
    if not episode or not has_video_source(episode, 'video') or (episode['status'] != 'published' and not is_admin()):
        abort(404)
    if (episode.get('video_storage') or 'local') == 'drive':
        return redirect(drive_preview_url(episode['video_drive_file_id']))
    return protected_video_response(episode['video_filename'])


@app.route('/media/subtitulo/<int:track_id>')
@profile_required
def stream_subtitle(track_id):
    track=query_one('SELECT st.*, c.status FROM subtitle_tracks st JOIN content c ON c.id=st.content_id WHERE st.id=%s',(track_id,))
    if not track or track['status'] != 'published':
        abort(404)
    if track.get('episode_id'):
        ep=query_one('SELECT id FROM episodes WHERE id=%s AND content_id=%s',(track['episode_id'],track['content_id']))
        if not ep:
            abort(404)
    return protected_subtitle_response(track['filename'])


@app.post('/api/progreso')
@profile_required
def save_progress():
    data = request.get_json(silent=True) or {}
    content_id = data.get('content_id')
    episode_id = data.get('episode_id') or None
    try:
        position = max(0, float(data.get('position_seconds', 0)))
        duration = max(0, float(data.get('duration_seconds', 0)))
    except (TypeError, ValueError):
        return jsonify({'ok': False}), 400
    if not content_id:
        return jsonify({'ok': False}), 400
    target = query_one('SELECT id,status FROM content WHERE id=%s', (content_id,))
    if not target or (target['status'] != 'published' and not is_admin()):
        return jsonify({'ok': False}), 404
    if episode_id:
        episode_target = query_one('SELECT id FROM episodes WHERE id=%s AND content_id=%s', (episode_id, content_id))
        if not episode_target:
            return jsonify({'ok': False}), 404
    completed = 1 if duration > 0 and (position / duration >= .92 or duration - position <= 45) else 0
    cur = mysql.connection.cursor()
    if episode_id:
        cur.execute('''
            INSERT INTO playback_progress (profile_id,content_id,episode_id,progress_key,position_seconds,duration_seconds,completed)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON DUPLICATE KEY UPDATE position_seconds=VALUES(position_seconds),duration_seconds=VALUES(duration_seconds),
            completed=VALUES(completed),updated_at=CURRENT_TIMESTAMP
        ''', (session['profile_id'], content_id, episode_id, f'episode:{episode_id}', position, duration, completed))
    else:
        cur.execute('''
            INSERT INTO playback_progress (profile_id,content_id,episode_id,progress_key,position_seconds,duration_seconds,completed)
            VALUES (%s,%s,NULL,%s,%s,%s,%s)
            ON DUPLICATE KEY UPDATE position_seconds=VALUES(position_seconds),duration_seconds=VALUES(duration_seconds),
            completed=VALUES(completed),updated_at=CURRENT_TIMESTAMP
        ''', (session['profile_id'], content_id, 'movie', position, duration, completed))
    history_key = f'episode:{episode_id}' if episode_id else 'movie'
    cur.execute('''
        INSERT INTO playback_history (profile_id,content_id,episode_id,history_key,last_position_seconds,duration_seconds,completed,watch_count,last_watched_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,1,CURRENT_TIMESTAMP)
        ON DUPLICATE KEY UPDATE last_position_seconds=VALUES(last_position_seconds),duration_seconds=VALUES(duration_seconds),
        completed=VALUES(completed),last_watched_at=CURRENT_TIMESTAMP
    ''', (session['profile_id'], content_id, episode_id, history_key, position, duration, completed))
    mysql.connection.commit()
    cur.close()
    return jsonify({'ok': True, 'completed': bool(completed)})


@app.post('/contenido/<int:content_id>/valorar')
@profile_required
def rate_content(content_id):
    item=query_one("SELECT id,status FROM content WHERE id=%s",(content_id,))
    if not item or (item['status']!='published' and not is_admin()): abort(404)
    try: score=int(request.form.get('score',0))
    except ValueError: score=0
    if score not in {1,2,3,4,5}: abort(400)
    cur=mysql.connection.cursor()
    cur.execute("""INSERT INTO ratings (profile_id,content_id,score) VALUES (%s,%s,%s)
                   ON DUPLICATE KEY UPDATE score=VALUES(score),updated_at=CURRENT_TIMESTAMP""",(session['profile_id'],content_id,score))
    mysql.connection.commit(); cur.close(); flash(f'Has valorado este título con {score}/5.','success')
    return redirect(url_for('content_detail',content_id=content_id))


@app.post('/contenido/<int:content_id>/valoracion/eliminar')
@profile_required
def delete_rating(content_id):
    cur=mysql.connection.cursor(); cur.execute('DELETE FROM ratings WHERE profile_id=%s AND content_id=%s',(session['profile_id'],content_id)); mysql.connection.commit(); cur.close()
    flash('Valoración eliminada.','info'); return redirect(url_for('content_detail',content_id=content_id))


@app.route('/mi-lista')
@profile_required
def my_list():
    items = query_all('''
        SELECT c.*, ml.created_at AS added_at,
               EXISTS(SELECT 1 FROM playback_progress pp WHERE pp.profile_id=ml.profile_id AND pp.content_id=c.id AND pp.completed=0 AND pp.position_seconds>=10) AS in_progress
        FROM my_list ml JOIN content c ON c.id=ml.content_id
        WHERE ml.profile_id=%s AND c.status='published' ORDER BY ml.created_at DESC
    ''', (session['profile_id'],))
    movies_list = [x for x in items if x['content_type']=='movie']
    series_list = [x for x in items if x['content_type']=='series']
    watching = [x for x in items if x.get('in_progress')]
    return render_template('my_list.html', items=items, movies_list=movies_list, series_list=series_list, watching=watching)


@app.route('/historial')
@profile_required
def history():
    rows = query_all('''
        SELECT h.*, c.title, c.content_type, c.poster_filename, c.backdrop_filename,
               e.title AS episode_title, e.season_number, e.episode_number, e.thumbnail_filename
        FROM playback_history h
        JOIN content c ON c.id=h.content_id
        LEFT JOIN episodes e ON e.id=h.episode_id
        WHERE h.profile_id=%s AND c.status='published'
        ORDER BY h.last_watched_at DESC
        LIMIT 100
    ''', (session['profile_id'],))
    for row in rows:
        row['watch_url'] = url_for('watch_episode', episode_id=row['episode_id']) if row.get('episode_id') else url_for('watch_content', content_id=row['content_id'])
        row['subtitle'] = f"T{row['season_number']} · E{row['episode_number']} · {row['episode_title']}" if row.get('episode_id') else 'Película'
        duration=float(row.get('duration_seconds') or 0); pos=float(row.get('last_position_seconds') or 0)
        row['progress_percent']=min(100,max(0,(pos/duration*100) if duration else 0))
    return render_template('history.html', rows=rows)


@app.post('/historial/<int:history_id>/eliminar')
@profile_required
def history_delete(history_id):
    cur=mysql.connection.cursor(); cur.execute('DELETE FROM playback_history WHERE id=%s AND profile_id=%s',(history_id,session['profile_id'])); mysql.connection.commit(); cur.close()
    return redirect(url_for('history'))


@app.post('/historial/limpiar')
@profile_required
def history_clear():
    cur=mysql.connection.cursor(); cur.execute('DELETE FROM playback_history WHERE profile_id=%s',(session['profile_id'],)); mysql.connection.commit(); cur.close()
    flash('Historial eliminado.', 'info')
    return redirect(url_for('history'))


@app.post('/mi-lista/<int:content_id>/toggle')
@profile_required
def toggle_list(content_id):
    content = query_one('SELECT id,status FROM content WHERE id=%s', (content_id,))
    if not content or (content['status'] != 'published' and not is_admin()):
        abort(404)
    existing = query_one('SELECT id FROM my_list WHERE profile_id=%s AND content_id=%s', (session['profile_id'], content_id))
    cur = mysql.connection.cursor()
    if existing:
        cur.execute('DELETE FROM my_list WHERE id=%s', (existing['id'],))
        flash('Eliminado de Mi lista.', 'info')
    else:
        cur.execute('INSERT INTO my_list (profile_id,content_id) VALUES (%s,%s)', (session['profile_id'], content_id))
        flash('Añadido a Mi lista.', 'success')
    mysql.connection.commit()
    cur.close()
    return redirect(request.referrer or url_for('content_detail', content_id=content_id))


@app.route('/perfiles')
@login_required
def profiles():
    profiles_list = query_all('SELECT * FROM profiles WHERE user_id=%s ORDER BY created_at,id', (session['user_id'],))
    if not profiles_list:
        ensure_default_profile(session['user_id'], session.get('name', 'Perfil'))
        profiles_list = query_all('SELECT * FROM profiles WHERE user_id=%s ORDER BY created_at,id', (session['user_id'],))
    return render_template('profiles.html', profiles=profiles_list, colors=PROFILE_COLORS)


@app.post('/perfiles/nuevo')
@login_required
def profile_new():
    count = query_one('SELECT COUNT(*) AS total FROM profiles WHERE user_id=%s', (session['user_id'],))['total']
    if count >= 5:
        flash('Puedes tener hasta 5 perfiles.', 'warning')
        return redirect(url_for('manage_profiles'))
    name = request.form.get('name', '').strip()
    color = request.form.get('avatar_color', 'violet')
    if not name:
        flash('Escribe un nombre para el perfil.', 'danger')
        return redirect(url_for('manage_profiles'))
    if color not in PROFILE_COLORS:
        color = 'violet'
    avatar = save_upload(request.files.get('avatar'), PROFILE_DIR, IMAGE_EXTENSIONS)
    cur = mysql.connection.cursor()
    cur.execute('INSERT INTO profiles (user_id,name,avatar_color,avatar_filename,last_activity_at) VALUES (%s,%s,%s,%s,CURRENT_TIMESTAMP)',
                (session['user_id'], name[:40], color, avatar))
    mysql.connection.commit(); cur.close()
    flash('Perfil creado.', 'success')
    return redirect(url_for('manage_profiles'))


@app.route('/perfil/<int:profile_id>/seleccionar', methods=['GET', 'POST'])
@login_required
def profile_select(profile_id):
    profile=query_one('SELECT * FROM profiles WHERE id=%s AND user_id=%s',(profile_id,session['user_id']))
    if not profile: abort(404)
    if profile.get('pin_hash'):
        if request.method=='GET': return render_template('profile_pin.html',profile=profile)
        pin=request.form.get('pin','').strip()
        if not check_password_hash(profile['pin_hash'],pin):
            flash('PIN incorrecto.','danger'); return render_template('profile_pin.html',profile=profile)
    session['profile_pin_unlocked']=profile['id']
    session['profile_id']=profile['id']; session['profile_name']=profile['name']
    cur=mysql.connection.cursor()
    cur.execute('UPDATE profiles SET last_activity_at=CURRENT_TIMESTAMP WHERE id=%s',(profile['id'],))
    mysql.connection.commit(); cur.close()
    return redirect(url_for('index'))


@app.route('/perfil/ajustes', methods=['GET','POST'])
@profile_required
def profile_settings():
    profile=current_profile()
    if request.method=='POST':
        section=request.form.get('section','profile')
        cur=mysql.connection.cursor()
        if section=='profile':
            name=request.form.get('name','').strip()[:40]; color=request.form.get('avatar_color','violet')
            if not name: cur.close(); flash('El nombre no puede estar vacío.','danger'); return redirect(url_for('profile_settings'))
            if color not in PROFILE_COLORS: color='violet'
            avatar=save_upload(request.files.get('avatar'),PROFILE_DIR,IMAGE_EXTENSIONS)
            if avatar: cur.execute('UPDATE profiles SET name=%s,avatar_color=%s,avatar_filename=%s WHERE id=%s',(name,color,avatar,profile['id']))
            else: cur.execute('UPDATE profiles SET name=%s,avatar_color=%s WHERE id=%s',(name,color,profile['id']))
            session['profile_name']=name; flash('Perfil actualizado.','success')
        elif section=='pin':
            action=request.form.get('pin_action','set'); current=request.form.get('current_pin','').strip()
            if profile.get('pin_hash') and not check_password_hash(profile['pin_hash'],current):
                cur.close(); flash('El PIN actual no es correcto.','danger'); return redirect(url_for('profile_settings'))
            if action=='remove':
                cur.execute('UPDATE profiles SET pin_hash=NULL WHERE id=%s',(profile['id'],)); flash('PIN eliminado.','success')
            else:
                new_pin=request.form.get('new_pin','').strip()
                if not re.fullmatch(r'\d{4}',new_pin):
                    cur.close(); flash('El PIN debe tener exactamente 4 números.','danger'); return redirect(url_for('profile_settings'))
                cur.execute('UPDATE profiles SET pin_hash=%s WHERE id=%s',(generate_password_hash(new_pin),profile['id'])); flash('PIN guardado.','success')
            session['profile_pin_unlocked']=profile['id']
        elif section=='playback':
            try: speed=float(request.form.get('default_speed','1') or 1)
            except ValueError: speed=1.0
            if speed not in {0.75,1.0,1.25,1.5,2.0}: speed=1.0
            cur.execute('UPDATE profiles SET autoplay_next=%s,autoplay_countdown=%s,autoplay_previews=%s,default_playback_speed=%s WHERE id=%s',
                (1 if request.form.get('autoplay_next') else 0,1 if request.form.get('autoplay_countdown') else 0,1 if request.form.get('autoplay_previews') else 0,speed,profile['id']))
            flash('Preferencias de reproducción guardadas.','success')
        elif section=='subtitles':
            lang=request.form.get('subtitle_language','es'); size=request.form.get('subtitle_size','medium')
            if lang not in PROFILE_LANGUAGES: lang='es'
            if size not in SUBTITLE_SIZES: size='medium'
            cur.execute('UPDATE profiles SET subtitles_enabled=%s,subtitle_language=%s,subtitle_size=%s WHERE id=%s',
                (1 if request.form.get('subtitles_enabled') else 0,lang,size,profile['id']))
            flash('Preferencias de subtítulos guardadas.','success')
        elif section=='language':
            lang=request.form.get('language','es')
            if lang not in PROFILE_LANGUAGES: lang='es'
            cur.execute('UPDATE profiles SET language=%s WHERE id=%s',(lang,profile['id'])); flash('Idioma guardado.','success')
        mysql.connection.commit(); cur.close()
        return redirect(url_for('profile_settings'))
    return render_template('profile_settings.html',profile=profile,colors=PROFILE_COLORS,languages=PROFILE_LANGUAGES)


@app.route('/perfiles/administrar')
@login_required
def manage_profiles():
    profiles_list=query_all('''SELECT p.*,
        (SELECT COUNT(*) FROM my_list ml WHERE ml.profile_id=p.id) AS list_count,
        (SELECT COUNT(*) FROM playback_progress pp WHERE pp.profile_id=p.id) AS progress_count,
        (SELECT COUNT(*) FROM ratings r WHERE r.profile_id=p.id) AS rating_count
        FROM profiles p WHERE p.user_id=%s ORDER BY p.created_at,p.id''',(session['user_id'],))
    return render_template('manage_profiles.html',profiles=profiles_list,colors=PROFILE_COLORS)


@app.route('/perfil/<int:profile_id>/administrar', methods=['GET','POST'])
@login_required
def manage_profile_edit(profile_id):
    profile=query_one('SELECT * FROM profiles WHERE id=%s AND user_id=%s',(profile_id,session['user_id']))
    if not profile: abort(404)
    if request.method=='POST':
        name=request.form.get('name','').strip()[:40]
        color=request.form.get('avatar_color','violet')
        if not name:
            flash('El nombre no puede estar vacío.','danger'); return redirect(url_for('manage_profile_edit',profile_id=profile_id))
        if color not in PROFILE_COLORS: color='violet'
        avatar=save_upload(request.files.get('avatar'),PROFILE_DIR,IMAGE_EXTENSIONS)
        cur=mysql.connection.cursor()
        if avatar:
            cur.execute('UPDATE profiles SET name=%s,avatar_color=%s,avatar_filename=%s WHERE id=%s AND user_id=%s',(name,color,avatar,profile_id,session['user_id']))
        else:
            cur.execute('UPDATE profiles SET name=%s,avatar_color=%s WHERE id=%s AND user_id=%s',(name,color,profile_id,session['user_id']))
        mysql.connection.commit(); cur.close()
        if session.get('profile_id')==profile_id: session['profile_name']=name
        flash('Perfil actualizado.','success')
        return redirect(url_for('manage_profiles'))
    return render_template('manage_profile_edit.html',profile=profile,colors=PROFILE_COLORS)


@app.route('/perfil/<int:profile_id>/eliminar', methods=['GET','POST'])
@login_required
def profile_delete(profile_id):
    profiles_list=query_all('SELECT id FROM profiles WHERE user_id=%s',(session['user_id'],))
    if len(profiles_list)<=1:
        flash('La cuenta debe conservar al menos un perfil.','warning')
        return redirect(url_for('manage_profiles'))
    profile=query_one('SELECT * FROM profiles WHERE id=%s AND user_id=%s',(profile_id,session['user_id']))
    if not profile: abort(404)
    if request.method=='GET':
        stats=query_one('''SELECT
            (SELECT COUNT(*) FROM my_list WHERE profile_id=%s) list_count,
            (SELECT COUNT(*) FROM playback_progress WHERE profile_id=%s) progress_count,
            (SELECT COUNT(*) FROM ratings WHERE profile_id=%s) rating_count''',(profile_id,profile_id,profile_id))
        return render_template('profile_delete.html',profile=profile,stats=stats)
    confirm=request.form.get('confirm_name','').strip()
    if confirm!=profile['name']:
        flash('Escribe exactamente el nombre del perfil para confirmar.','danger')
        return redirect(url_for('profile_delete',profile_id=profile_id))
    cur=mysql.connection.cursor(); cur.execute('DELETE FROM profiles WHERE id=%s AND user_id=%s',(profile_id,session['user_id']))
    mysql.connection.commit(); cur.close()
    if profile.get('avatar_filename'):
        avatar_path=os.path.join(PROFILE_DIR,profile['avatar_filename'])
        if os.path.isfile(avatar_path):
            try: os.remove(avatar_path)
            except OSError: pass
    if session.get('profile_id')==profile_id:
        session.pop('profile_id',None); session.pop('profile_name',None); session.pop('profile_pin_unlocked',None)
    flash('Perfil eliminado definitivamente.','info')
    return redirect(url_for('profiles'))


@app.route('/notificaciones')
@login_required
def notifications():
    items = query_all('''SELECT * FROM notifications WHERE user_id=%s ORDER BY created_at DESC LIMIT 100''',
                      (session['user_id'],))
    return render_template('notifications.html', notifications=items)


@app.post('/notificaciones/marcar-todas')
@login_required
def notifications_mark_all():
    cur = mysql.connection.cursor()
    cur.execute('UPDATE notifications SET is_read=1, read_at=COALESCE(read_at,CURRENT_TIMESTAMP) WHERE user_id=%s AND is_read=0',
                (session['user_id'],))
    mysql.connection.commit(); cur.close()
    return redirect(url_for('notifications'))


@app.post('/notificaciones/<int:notification_id>/eliminar')
@login_required
def notification_delete(notification_id):
    cur = mysql.connection.cursor()
    cur.execute('DELETE FROM notifications WHERE id=%s AND user_id=%s', (notification_id, session['user_id']))
    mysql.connection.commit(); cur.close()
    return redirect(url_for('notifications'))


@app.route('/notificaciones/<int:notification_id>/abrir')
@login_required
def notification_open(notification_id):
    item = query_one('SELECT * FROM notifications WHERE id=%s AND user_id=%s', (notification_id, session['user_id']))
    if not item:
        abort(404)
    cur = mysql.connection.cursor()
    cur.execute('UPDATE notifications SET is_read=1, read_at=COALESCE(read_at,CURRENT_TIMESTAMP) WHERE id=%s', (notification_id,))
    mysql.connection.commit(); cur.close()
    target = item.get('action_url') or url_for('notifications')
    if not target.startswith('/'):
        target = url_for('notifications')
    return redirect(target)



@app.route('/registro', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name'].strip()
        email = request.form['email'].strip().lower()
        password = request.form['password']
        if len(password) < 6:
            flash('La contraseña debe tener al menos 6 caracteres.', 'danger')
            return render_template('register.html')
        if query_one('SELECT id FROM users WHERE email=%s', (email,)):
            flash('Ya existe una cuenta con ese correo.', 'danger')
            return render_template('register.html')
        cur = mysql.connection.cursor()
        cur.execute("INSERT INTO users (name,email,password_hash,role) VALUES (%s,%s,%s,'user')",
                    (name, email, generate_password_hash(password)))
        user_id = cur.lastrowid
        cur.execute('INSERT INTO profiles (user_id,name,avatar_color) VALUES (%s,%s,%s)', (user_id, name[:40], 'violet'))
        mysql.connection.commit()
        cur.close()
        flash('Cuenta creada. Ya puedes iniciar sesión.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET' and session.get('user_id'):
        return redirect(url_for('index') if session.get('profile_id') else url_for('profiles'))
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        password = request.form['password']
        user = query_one('SELECT * FROM users WHERE email=%s', (email,))
        if not user or not check_password_hash(user['password_hash'], password):
            flash('Correo o contraseña incorrectos.', 'danger')
            return render_template('login.html')
        session.clear()
        session['user_id'] = user['id']
        session['name'] = user['name']
        session['role'] = user['role']
        session.permanent = True
        ensure_default_profile(user['id'], user['name'])
        return redirect(url_for('profiles'))
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/admin')
@admin_required
def admin_dashboard():
    q=request.args.get('q','').strip(); status=request.args.get('status','').strip(); content_type=request.args.get('type','').strip()
    where=['1=1']; params=[]
    if q: where.append('(c.title LIKE %s OR c.director LIKE %s)'); params += [f'%{q}%',f'%{q}%']
    if status in CONTENT_STATUSES: where.append('c.status=%s'); params.append(status)
    if content_type in {'movie','series'}: where.append('c.content_type=%s'); params.append(content_type)
    contents=query_all(f"""SELECT c.*, ROUND(AVG(r.score),1) rating_average, COUNT(DISTINCT r.id) rating_count,
                           COUNT(DISTINCT e.id) episode_count FROM content c
                           LEFT JOIN ratings r ON r.content_id=c.id LEFT JOIN episodes e ON e.content_id=c.id
                           WHERE {' AND '.join(where)} GROUP BY c.id ORDER BY c.created_at DESC""",tuple(params))
    users=query_all("""SELECT u.id,u.name,u.email,u.role,u.created_at,COUNT(DISTINCT p.id) profile_count
                       FROM users u LEFT JOIN profiles p ON p.user_id=u.id GROUP BY u.id ORDER BY u.created_at DESC LIMIT 50""")
    metrics={
      'content':query_one('SELECT COUNT(*) total FROM content')['total'],
      'published':query_one("SELECT COUNT(*) total FROM content WHERE status='published'")['total'],
      'draft':query_one("SELECT COUNT(*) total FROM content WHERE status='draft'")['total'],
      'upcoming':query_one("SELECT COUNT(*) total FROM content WHERE status='upcoming'")['total'],
      'users':query_one('SELECT COUNT(*) total FROM users')['total'],
      'profiles':query_one('SELECT COUNT(*) total FROM profiles')['total'],
      'episodes':query_one('SELECT COUNT(*) total FROM episodes')['total'],
      'ratings':query_one('SELECT COUNT(*) total FROM ratings')['total'],
      'plays':query_one('SELECT COUNT(*) total FROM playback_history')['total'],
      'notifications':query_one('SELECT COUNT(*) total FROM notifications')['total'],
    }
    top_content=query_all("""SELECT c.id,c.title,c.content_type,c.poster_filename,COUNT(DISTINCT h.id) plays,ROUND(AVG(r.score),1) rating
                             FROM content c LEFT JOIN playback_history h ON h.content_id=c.id LEFT JOIN ratings r ON r.content_id=c.id
                             GROUP BY c.id ORDER BY plays DESC,rating DESC LIMIT 6""")
    recent_activity=query_all("""SELECT h.last_watched_at,c.title,p.name profile_name,e.title episode_title
                                 FROM playback_history h JOIN content c ON c.id=h.content_id JOIN profiles p ON p.id=h.profile_id
                                 LEFT JOIN episodes e ON e.id=h.episode_id ORDER BY h.last_watched_at DESC LIMIT 8""")
    latest_notifications=query_all("""SELECT n.*,u.name user_name FROM notifications n JOIN users u ON u.id=n.user_id
                                      ORDER BY n.created_at DESC LIMIT 8""")
    return render_template('admin_dashboard.html',contents=contents,users=users,metrics=metrics,genres=get_genres(),top_content=top_content,
                           recent_activity=recent_activity,latest_notifications=latest_notifications,backup_count=len(backup_files()),filters={'q':q,'status':status,'type':content_type})


@app.route('/admin/contenido/nuevo', methods=['GET', 'POST'])
@admin_required
def admin_content_new():
    if request.method == 'POST':
        return save_content_form()
    return render_template('admin_content_form.html', item=None, genres=get_genres(), selected_genre_ids=[])


@app.route('/admin/contenido/<int:content_id>/editar', methods=['GET', 'POST'])
@admin_required
def admin_content_edit(content_id):
    item = query_one('SELECT * FROM content WHERE id=%s', (content_id,))
    if not item:
        abort(404)
    if request.method == 'POST':
        return save_content_form(item)
    return render_template('admin_content_form.html', item=item, genres=get_genres(), selected_genre_ids=[g['id'] for g in get_content_genres(content_id)])


def save_content_form(existing=None):
    title = request.form['title'].strip()
    content_type = request.form['content_type']
    description = request.form.get('description', '').strip()
    tagline = request.form.get('tagline', '').strip()
    year = request.form.get('year') or None
    age_rating = request.form.get('age_rating', '').strip()
    duration_minutes = request.form.get('duration_minutes') or None
    genre_ids = request.form.getlist('genre_ids')
    genres = ''
    director = request.form.get('director', '').strip()
    cast_members = request.form.get('cast_members', '').strip()
    country = request.form.get('country', '').strip()
    language = request.form.get('language', '').strip()
    is_featured = 1 if request.form.get('is_featured') else 0
    status = request.form.get('status', 'draft')
    premiere_at = request.form.get('premiere_at') or None
    if status not in CONTENT_STATUSES:
        status = 'draft'
    if status != 'upcoming':
        premiere_at = None
    poster = save_upload(request.files.get('poster'), POSTER_DIR, IMAGE_EXTENSIONS) or (existing['poster_filename'] if existing else None)
    backdrop = save_upload(request.files.get('backdrop'), BACKDROP_DIR, IMAGE_EXTENSIONS) or (existing['backdrop_filename'] if existing else None)
    video_storage = request.form.get('video_storage', (existing.get('video_storage') if existing else 'local') or 'local')
    if video_storage not in {'local','drive'}:
        video_storage = 'local'
    manual_video = request.form.get('video_filename','').strip()
    if manual_video and os.path.basename(manual_video) != manual_video:
        flash('El nombre del vídeo local no puede contener rutas o carpetas.','danger'); return redirect(request.url)
    video_filename = manual_video or (existing.get('video_filename') if existing else None)
    video_drive_file_id = existing.get('video_drive_file_id') if existing else None
    drive_video_value = request.form.get('video_drive_url','').strip()
    if drive_video_value:
        video_drive_file_id = extract_drive_file_id(drive_video_value)
        if not video_drive_file_id:
            flash('El enlace o ID de Google Drive del vídeo no es válido.','danger'); return redirect(request.url)
    uploaded_video = request.files.get('video')
    if uploaded_video and uploaded_video.filename:
        if not allowed(uploaded_video.filename, VIDEO_EXTENSIONS):
            flash('Formato de vídeo no compatible. Usa MP4/WebM/M4V.','danger'); return redirect(request.url)
        video_filename = save_upload(uploaded_video, VIDEO_DIR, VIDEO_EXTENSIONS)
        video_storage = 'local'
    if content_type == 'movie' and video_storage == 'drive' and not video_drive_file_id:
        flash('Pega el enlace o ID de Google Drive de la película.','danger'); return redirect(request.url)

    trailer_storage = request.form.get('trailer_storage', (existing.get('trailer_storage') if existing else 'local') or 'local')
    if trailer_storage not in {'local','drive'}:
        trailer_storage = 'local'
    manual_trailer = request.form.get('trailer_filename','').strip()
    if manual_trailer and os.path.basename(manual_trailer) != manual_trailer:
        flash('El nombre del tráiler local no puede contener rutas.','danger'); return redirect(request.url)
    trailer_filename = manual_trailer or (existing.get('trailer_filename') if existing else None)
    trailer_drive_file_id = existing.get('trailer_drive_file_id') if existing else None
    drive_trailer_value = request.form.get('trailer_drive_url','').strip()
    if drive_trailer_value:
        trailer_drive_file_id = extract_drive_file_id(drive_trailer_value)
        if not trailer_drive_file_id:
            flash('El enlace o ID de Google Drive del tráiler no es válido.','danger'); return redirect(request.url)
    uploaded_trailer = request.files.get('trailer')
    if uploaded_trailer and uploaded_trailer.filename:
        if not allowed(uploaded_trailer.filename, VIDEO_EXTENSIONS):
            flash('Formato de tráiler no compatible.','danger'); return redirect(request.url)
        trailer_filename = save_upload(uploaded_trailer, TRAILER_DIR, VIDEO_EXTENSIONS)
        trailer_storage = 'local'

    cur = mysql.connection.cursor()
    if is_featured:
        cur.execute('UPDATE content SET is_featured=0')
    values = (title, content_type, description, tagline, year, age_rating, duration_minutes, genres, director,
              cast_members, country, language, poster, backdrop, video_filename, video_storage, video_drive_file_id,
              trailer_filename, trailer_storage, trailer_drive_file_id, is_featured, status, premiere_at)
    if existing:
        cur.execute('''UPDATE content SET title=%s,content_type=%s,description=%s,tagline=%s,year=%s,age_rating=%s,
            duration_minutes=%s,genres=%s,director=%s,cast_members=%s,country=%s,language=%s,poster_filename=%s,
            backdrop_filename=%s,video_filename=%s,video_storage=%s,video_drive_file_id=%s,
            trailer_filename=%s,trailer_storage=%s,trailer_drive_file_id=%s,is_featured=%s,status=%s,premiere_at=%s WHERE id=%s''', values + (existing['id'],))
        content_id = existing['id']
    else:
        cur.execute('''INSERT INTO content (title,content_type,description,tagline,year,age_rating,duration_minutes,genres,
            director,cast_members,country,language,poster_filename,backdrop_filename,video_filename,video_storage,video_drive_file_id,
            trailer_filename,trailer_storage,trailer_drive_file_id,is_featured,status,premiere_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''', values)
        content_id = cur.lastrowid
    mysql.connection.commit()
    cur.close()
    sync_content_genres(content_id, genre_ids)
    became_published = status == 'published' and (not existing or existing.get('status') != 'published')
    if became_published:
        label = 'Nueva película disponible' if content_type == 'movie' else 'Nueva serie disponible'
        broadcast_notification(label, f'{title} ya está disponible en Veyra.', 'new_content',
                               url_for('content_detail', content_id=content_id), exclude_user_id=session.get('user_id'))
    flash('Contenido guardado.', 'success')
    return redirect(url_for('content_detail', content_id=content_id))


@app.post('/admin/notificaciones/enviar')
@admin_required
def admin_notification_send():
    title = request.form.get('title', '').strip()
    message = request.form.get('message', '').strip()
    action_url = request.form.get('action_url', '').strip() or None
    if not title or not message:
        flash('Escribe un título y un mensaje para la notificación.', 'warning')
        return redirect(url_for('admin_dashboard'))
    if action_url and not action_url.startswith('/'):
        flash('El enlace debe ser una ruta interna que empiece por /.', 'warning')
        return redirect(url_for('admin_dashboard'))
    broadcast_notification(title, message, 'admin', action_url)
    flash('Notificación enviada a todas las cuentas.', 'success')
    return redirect(url_for('admin_dashboard'))




@app.route('/admin/contenido/<int:content_id>/subtitulos', methods=['GET','POST'])
@admin_required
def admin_content_subtitles(content_id):
    item=query_one('SELECT * FROM content WHERE id=%s',(content_id,))
    if not item: abort(404)
    if request.method=='POST':
        return save_subtitle_track(content_id, None)
    return render_template('admin_subtitles.html', item=item, episode=None, tracks=get_subtitle_tracks(content_id))


@app.route('/admin/episodio/<int:episode_id>/subtitulos', methods=['GET','POST'])
@admin_required
def admin_episode_subtitles(episode_id):
    episode=query_one('SELECT e.*,c.title series_title FROM episodes e JOIN content c ON c.id=e.content_id WHERE e.id=%s',(episode_id,))
    if not episode: abort(404)
    if request.method=='POST':
        return save_subtitle_track(episode['content_id'], episode_id)
    return render_template('admin_subtitles.html', item=None, episode=episode, tracks=get_subtitle_tracks(episode['content_id'],episode_id))


def save_subtitle_track(content_id, episode_id):
    language_code=request.form.get('language_code','').strip().lower()[:10]
    language_name=request.form.get('language_name','').strip()[:80]
    is_default=1 if request.form.get('is_default') else 0
    upload=request.files.get('subtitle')
    if not language_code or not language_name or not upload or not upload.filename:
        flash('Indica idioma y selecciona un archivo .vtt.','warning')
        return redirect(request.url)
    if not allowed(upload.filename,SUBTITLE_EXTENSIONS):
        flash('Los subtítulos deben ser archivos .vtt.','danger')
        return redirect(request.url)
    filename=save_upload(upload,SUBTITLE_DIR,SUBTITLE_EXTENSIONS)
    if episode_id:
        old=query_one('SELECT id,filename FROM subtitle_tracks WHERE content_id=%s AND episode_id=%s AND language_code=%s',(content_id,episode_id,language_code))
    else:
        old=query_one('SELECT id,filename FROM subtitle_tracks WHERE content_id=%s AND episode_id IS NULL AND language_code=%s',(content_id,language_code))
    cur=mysql.connection.cursor()
    if is_default:
        if episode_id:
            cur.execute('UPDATE subtitle_tracks SET is_default=0 WHERE content_id=%s AND episode_id=%s',(content_id,episode_id))
        else:
            cur.execute('UPDATE subtitle_tracks SET is_default=0 WHERE content_id=%s AND episode_id IS NULL',(content_id,))
    if old:
        cur.execute('UPDATE subtitle_tracks SET language_name=%s,filename=%s,is_default=%s WHERE id=%s',(language_name,filename,is_default,old['id']))
    else:
        cur.execute('INSERT INTO subtitle_tracks (content_id,episode_id,language_code,language_name,filename,is_default) VALUES (%s,%s,%s,%s,%s,%s)',(content_id,episode_id,language_code,language_name,filename,is_default))
    mysql.connection.commit(); cur.close()
    if old:
        old_path=os.path.join(SUBTITLE_DIR,old['filename'])
        if os.path.isfile(old_path):
            try: os.remove(old_path)
            except OSError: pass
    flash('Pista de subtítulos guardada.','success')
    return redirect(request.url)


@app.post('/admin/subtitulos/<int:track_id>/eliminar')
@admin_required
def admin_subtitle_delete(track_id):
    track=query_one('SELECT * FROM subtitle_tracks WHERE id=%s',(track_id,))
    if not track: abort(404)
    cur=mysql.connection.cursor(); cur.execute('DELETE FROM subtitle_tracks WHERE id=%s',(track_id,)); mysql.connection.commit(); cur.close()
    path=os.path.join(SUBTITLE_DIR,track['filename'])
    if os.path.isfile(path):
        try: os.remove(path)
        except OSError: pass
    flash('Subtítulo eliminado.','info')
    if track.get('episode_id'):
        return redirect(url_for('admin_episode_subtitles',episode_id=track['episode_id']))
    return redirect(url_for('admin_content_subtitles',content_id=track['content_id']))


@app.route('/admin/colecciones')
@admin_required
def admin_collections():
    rows=query_all('SELECT co.*,COUNT(ci.content_id) item_count FROM collections co LEFT JOIN collection_items ci ON ci.collection_id=co.id GROUP BY co.id ORDER BY co.sort_order,co.title')
    return render_template('admin_collections.html',collections=rows)

@app.route('/admin/colecciones/nueva',methods=['GET','POST'])
@admin_required
def admin_collection_new():
    if request.method=='POST': return save_collection_form()
    return render_template('admin_collection_form.html',collection=None,contents=query_all('SELECT id,title,content_type,status FROM content ORDER BY title'),selected_ids=[])

@app.route('/admin/colecciones/<int:collection_id>/editar',methods=['GET','POST'])
@admin_required
def admin_collection_edit(collection_id):
    col=query_one('SELECT * FROM collections WHERE id=%s',(collection_id,))
    if not col: abort(404)
    if request.method=='POST': return save_collection_form(col)
    selected=[r['content_id'] for r in query_all('SELECT content_id FROM collection_items WHERE collection_id=%s ORDER BY sort_order',(collection_id,))]
    return render_template('admin_collection_form.html',collection=col,contents=query_all('SELECT id,title,content_type,status FROM content ORDER BY title'),selected_ids=selected)

def save_collection_form(existing=None):
    title=request.form.get('title','').strip(); description=request.form.get('description','').strip()
    if not title: flash('La colección necesita un nombre.','danger'); return redirect(request.url)
    ids=[]
    for raw in request.form.getlist('content_ids'):
        try: ids.append(int(raw))
        except ValueError: pass
    cover=save_upload(request.files.get('cover'),COLLECTION_DIR,IMAGE_EXTENSIONS) or (existing.get('cover_filename') if existing else None)
    visible=1 if request.form.get('is_visible') else 0; home=1 if request.form.get('is_home_featured') else 0
    try: order=int(request.form.get('sort_order') or 0)
    except ValueError: order=0
    slug=existing.get('slug') if existing else make_slug(title)
    if not existing:
        base=slug; n=2
        while query_one('SELECT id FROM collections WHERE slug=%s',(slug,)): slug=f'{base}-{n}'; n+=1
    cur=mysql.connection.cursor()
    if existing: cur.execute('UPDATE collections SET title=%s,description=%s,cover_filename=%s,is_visible=%s,is_home_featured=%s,sort_order=%s WHERE id=%s',(title,description,cover,visible,home,order,existing['id'])); cid=existing['id']
    else: cur.execute('INSERT INTO collections(title,slug,description,cover_filename,is_visible,is_home_featured,sort_order) VALUES(%s,%s,%s,%s,%s,%s,%s)',(title,slug,description,cover,visible,home,order)); cid=cur.lastrowid
    cur.execute('DELETE FROM collection_items WHERE collection_id=%s',(cid,))
    if ids: cur.executemany('INSERT INTO collection_items(collection_id,content_id,sort_order) VALUES(%s,%s,%s)',[(cid,x,i) for i,x in enumerate(ids,1)])
    mysql.connection.commit(); cur.close(); flash('Colección guardada.','success'); return redirect(url_for('admin_collections'))

@app.post('/admin/colecciones/<int:collection_id>/eliminar')
@admin_required
def admin_collection_delete(collection_id):
    cur=mysql.connection.cursor(); cur.execute('DELETE FROM collections WHERE id=%s',(collection_id,)); mysql.connection.commit(); cur.close(); flash('Colección eliminada.','success'); return redirect(url_for('admin_collections'))

@app.route('/admin/copias')
@admin_required
def admin_backups():
    return render_template('admin_backups.html', backups=backup_files(), mysqldump_available=bool(find_mysqldump()))


@app.post('/admin/copias/crear')
@admin_required
def admin_backup_create():
    binary=find_mysqldump()
    if not binary:
        flash('No se encontró mysqldump. Configura MYSQLDUMP_BIN con la ruta al ejecutable.','danger')
        return redirect(url_for('admin_backups'))
    name=datetime.now().strftime('veyra_%Y%m%d_%H%M%S.sql')
    path=os.path.join(BACKUP_DIR,name)
    cmd=[binary,'--host',app.config['MYSQL_HOST'],'--user',app.config['MYSQL_USER'],'--single-transaction','--routines','--triggers','--events','--default-character-set=utf8mb4',f'--result-file={path}',app.config['MYSQL_DB']]
    env=os.environ.copy()
    if app.config['MYSQL_PASSWORD']:
        env['MYSQL_PWD']=app.config['MYSQL_PASSWORD']
    try:
        result=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=180)
        if result.returncode!=0:
            if os.path.isfile(path): os.remove(path)
            raise RuntimeError(result.stderr.strip() or 'mysqldump devolvió un error')
    except Exception as exc:
        flash(f'No se pudo crear la copia: {exc}','danger')
        return redirect(url_for('admin_backups'))
    flash('Copia de seguridad creada.','success')
    return redirect(url_for('admin_backups'))


@app.route('/admin/copias/<name>/descargar')
@admin_required
def admin_backup_download(name):
    if not re.fullmatch(r'veyra_[0-9]{8}_[0-9]{6}\.sql',name): abort(404)
    path=os.path.realpath(os.path.join(BACKUP_DIR,name)); base=os.path.realpath(BACKUP_DIR)
    if os.path.commonpath([path,base])!=base or not os.path.isfile(path): abort(404)
    return send_file(path,as_attachment=True,download_name=name,mimetype='application/sql')


@app.post('/admin/copias/<name>/eliminar')
@admin_required
def admin_backup_delete(name):
    if not re.fullmatch(r'veyra_[0-9]{8}_[0-9]{6}\.sql',name): abort(404)
    path=os.path.realpath(os.path.join(BACKUP_DIR,name)); base=os.path.realpath(BACKUP_DIR)
    if os.path.commonpath([path,base])!=base or not os.path.isfile(path): abort(404)
    os.remove(path); flash('Copia eliminada.','info')
    return redirect(url_for('admin_backups'))


@app.post('/admin/generos/nuevo')
@admin_required
def admin_genre_new():
    name=request.form.get('name','').strip()
    if not name: return redirect(url_for('admin_dashboard'))
    slug=re.sub(r'[^a-z0-9]+','-',name.lower().strip()).strip('-')[:80] or uuid4().hex[:8]
    cur=mysql.connection.cursor()
    try:
        cur.execute('INSERT INTO genres (name,slug) VALUES (%s,%s)',(name[:80],slug)); mysql.connection.commit(); flash('Género creado.','success')
    except Exception:
        mysql.connection.rollback(); flash('Ese género ya existe.','warning')
    finally: cur.close()
    return redirect(url_for('admin_dashboard'))


@app.post('/admin/generos/<int:genre_id>/eliminar')
@admin_required
def admin_genre_delete(genre_id):
    cur=mysql.connection.cursor(); cur.execute('DELETE FROM genres WHERE id=%s',(genre_id,)); mysql.connection.commit(); cur.close(); flash('Género eliminado.','info')
    return redirect(url_for('admin_dashboard'))


@app.post('/admin/contenido/<int:content_id>/destacar')
@admin_required
def admin_content_feature(content_id):
    item=query_one('SELECT id FROM content WHERE id=%s',(content_id,))
    if not item: abort(404)
    cur=mysql.connection.cursor(); cur.execute('UPDATE content SET is_featured=0'); cur.execute('UPDATE content SET is_featured=1 WHERE id=%s',(content_id,)); mysql.connection.commit(); cur.close()
    flash('Contenido destacado actualizado.','success'); return redirect(url_for('admin_dashboard'))


@app.post('/admin/contenido/<int:content_id>/eliminar')
@admin_required
def admin_content_delete(content_id):
    cur = mysql.connection.cursor()
    cur.execute('DELETE FROM content WHERE id=%s', (content_id,))
    mysql.connection.commit()
    cur.close()
    flash('Contenido eliminado.', 'info')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/serie/<int:content_id>/temporada/nueva', methods=['GET', 'POST'])
@admin_required
def admin_season_new(content_id):
    series_item = query_one("SELECT * FROM content WHERE id=%s AND content_type='series'", (content_id,))
    if not series_item:
        abort(404)
    if request.method == 'POST':
        number = int(request.form['season_number'])
        title = request.form.get('title', '').strip() or f'Temporada {number}'
        description = request.form.get('description', '').strip()
        release_year = request.form.get('release_year') or None
        poster = save_upload(request.files.get('poster'), POSTER_DIR, IMAGE_EXTENSIONS)
        cur = mysql.connection.cursor()
        cur.execute('''INSERT INTO seasons (content_id,season_number,title,description,release_year,poster_filename)
                       VALUES (%s,%s,%s,%s,%s,%s)''', (content_id, number, title, description, release_year, poster))
        mysql.connection.commit()
        cur.close()
        flash('Temporada creada.', 'success')
        return redirect(url_for('content_detail', content_id=content_id))
    return render_template('admin_season_form.html', series_item=series_item)


@app.route('/admin/serie/<int:content_id>/episodio/nuevo', methods=['GET', 'POST'])
@admin_required
def admin_episode_new(content_id):
    series_item = query_one("SELECT * FROM content WHERE id=%s AND content_type='series'", (content_id,))
    if not series_item:
        abort(404)
    seasons = query_all('SELECT * FROM seasons WHERE content_id=%s ORDER BY season_number', (content_id,))
    if request.method == 'POST':
        season_number = int(request.form['season_number'])
        episode_number = int(request.form['episode_number'])
        title = request.form['title'].strip()
        description = request.form.get('description', '').strip()
        duration_minutes = request.form.get('duration_minutes') or None
        release_date = request.form.get('release_date') or None
        thumbnail = save_upload(request.files.get('thumbnail'), THUMB_DIR, IMAGE_EXTENSIONS)
        video_storage = request.form.get('video_storage','local')
        if video_storage not in {'local','drive'}:
            video_storage = 'local'
        video_filename = request.form.get('video_filename','').strip()
        if video_filename and os.path.basename(video_filename) != video_filename:
            flash('El nombre del vídeo local no puede contener rutas o carpetas.','danger'); return redirect(request.url)
        video_drive_file_id = None
        drive_value = request.form.get('video_drive_url','').strip()
        if drive_value:
            video_drive_file_id = extract_drive_file_id(drive_value)
            if not video_drive_file_id:
                flash('El enlace o ID de Google Drive del episodio no es válido.','danger'); return redirect(request.url)
        uploaded_video = request.files.get('video')
        if uploaded_video and uploaded_video.filename:
            if not allowed(uploaded_video.filename, VIDEO_EXTENSIONS):
                flash('Usa MP4/WebM/M4V.','danger'); return redirect(request.url)
            video_filename = save_upload(uploaded_video, VIDEO_DIR, VIDEO_EXTENSIONS)
            video_storage = 'local'
        if video_storage == 'local' and not video_filename:
            flash('Indica un archivo local o selecciona Google Drive.','danger'); return redirect(request.url)
        if video_storage == 'drive' and not video_drive_file_id:
            flash('Pega el enlace o ID de Google Drive del episodio.','danger'); return redirect(request.url)
        cur = mysql.connection.cursor()
        cur.execute('''INSERT INTO episodes (content_id,season_number,episode_number,title,description,duration_minutes,
                       thumbnail_filename,release_date,video_filename,video_storage,video_drive_file_id)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                    (content_id,season_number,episode_number,title,description,duration_minutes,thumbnail,release_date,
                     video_filename,video_storage,video_drive_file_id))
        mysql.connection.commit()
        cur.close()
        if series_item.get('status') == 'published':
            broadcast_notification('Nuevo episodio',
                                   f'{series_item["title"]}: T{season_number} E{episode_number} · {title} ya está disponible.',
                                   'new_episode', url_for('content_detail', content_id=content_id),
                                   exclude_user_id=session.get('user_id'))
        flash('Episodio añadido.', 'success')
        return redirect(url_for('content_detail', content_id=content_id))
    return render_template('admin_episode_form.html', series_item=series_item, seasons=seasons)


@app.post('/admin/temporada/<int:season_id>/eliminar')
@admin_required
def admin_season_delete(season_id):
    season = query_one('SELECT * FROM seasons WHERE id=%s', (season_id,))
    if not season:
        abort(404)
    cur = mysql.connection.cursor()
    cur.execute('DELETE FROM episodes WHERE content_id=%s AND season_number=%s', (season['content_id'], season['season_number']))
    cur.execute('DELETE FROM seasons WHERE id=%s', (season_id,))
    mysql.connection.commit()
    cur.close()
    flash('Temporada y sus episodios eliminados.', 'info')
    return redirect(url_for('content_detail', content_id=season['content_id']))


@app.post('/admin/episodio/<int:episode_id>/eliminar')
@admin_required
def admin_episode_delete(episode_id):
    episode = query_one('SELECT content_id FROM episodes WHERE id=%s', (episode_id,))
    if not episode:
        abort(404)
    cur = mysql.connection.cursor()
    cur.execute('DELETE FROM episodes WHERE id=%s', (episode_id,))
    mysql.connection.commit()
    cur.close()
    flash('Episodio eliminado.', 'info')
    return redirect(url_for('content_detail', content_id=episode['content_id']))


@app.errorhandler(413)
def too_large(_):
    return 'El archivo supera el límite configurado. Sube el vídeo directamente al servidor y usa su nombre de archivo.', 413


if __name__ == '__main__':
    app.run(debug=True)
