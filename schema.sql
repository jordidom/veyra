CREATE DATABASE IF NOT EXISTS veyra_db
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;

USE veyra_db;

-- =========================================================
-- VEYRA v12 - ESQUEMA COMPLETO
-- Para instalaciones nuevas.
-- =========================================================

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    email VARCHAR(190) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('user','admin') NOT NULL DEFAULT 'user',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS profiles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    name VARCHAR(40) NOT NULL,
    avatar_color VARCHAR(20) NOT NULL DEFAULT 'violet',
    avatar_filename VARCHAR(255) NULL,
    pin_hash VARCHAR(255) NULL,

    autoplay_next TINYINT(1) NOT NULL DEFAULT 1,
    autoplay_countdown TINYINT(1) NOT NULL DEFAULT 1,
    autoplay_previews TINYINT(1) NOT NULL DEFAULT 0,
    default_playback_speed DECIMAL(3,2) NOT NULL DEFAULT 1.00,

    subtitles_enabled TINYINT(1) NOT NULL DEFAULT 0,
    subtitle_language VARCHAR(10) NOT NULL DEFAULT 'es',
    subtitle_size VARCHAR(12) NOT NULL DEFAULT 'medium',

    language VARCHAR(10) NOT NULL DEFAULT 'es',

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_activity_at TIMESTAMP NULL DEFAULT NULL,

    KEY idx_profiles_user (user_id),

    CONSTRAINT fk_profile_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS content (
    id INT AUTO_INCREMENT PRIMARY KEY,

    title VARCHAR(180) NOT NULL,
    content_type ENUM('movie','series') NOT NULL,

    description TEXT NULL,
    tagline VARCHAR(255) NULL,
    year SMALLINT NULL,
    age_rating VARCHAR(20) NULL,
    duration_minutes SMALLINT NULL,

    genres VARCHAR(255) NULL,
    director VARCHAR(180) NULL,
    cast_members TEXT NULL,
    country VARCHAR(120) NULL,
    language VARCHAR(120) NULL,

    poster_filename VARCHAR(255) NULL,
    backdrop_filename VARCHAR(255) NULL,

    -- Película principal
    video_filename VARCHAR(255) NULL,
    video_storage VARCHAR(20) NOT NULL DEFAULT 'local',
    video_drive_file_id VARCHAR(255) NULL,

    -- Tráiler
    trailer_filename VARCHAR(255) NULL,
    trailer_storage VARCHAR(20) NOT NULL DEFAULT 'local',
    trailer_drive_file_id VARCHAR(255) NULL,

    is_featured TINYINT(1) NOT NULL DEFAULT 0,

    status ENUM('draft','published','hidden','upcoming')
        NOT NULL DEFAULT 'published',

    premiere_at DATETIME NULL,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    KEY idx_content_type_status (content_type, status),
    KEY idx_content_featured (is_featured),
    KEY idx_content_year (year),
    KEY idx_content_premiere (premiere_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS seasons (
    id INT AUTO_INCREMENT PRIMARY KEY,

    content_id INT NOT NULL,
    season_number INT NOT NULL,

    title VARCHAR(180) NULL,
    description TEXT NULL,
    release_year SMALLINT NULL,
    poster_filename VARCHAR(255) NULL,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    UNIQUE KEY unique_season (content_id, season_number),

    CONSTRAINT fk_season_content
        FOREIGN KEY (content_id)
        REFERENCES content(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS episodes (
    id INT AUTO_INCREMENT PRIMARY KEY,

    content_id INT NOT NULL,
    season_number INT NOT NULL,
    episode_number INT NOT NULL,

    title VARCHAR(180) NOT NULL,
    description TEXT NULL,
    duration_minutes SMALLINT NULL,
    thumbnail_filename VARCHAR(255) NULL,
    release_date DATE NULL,

    -- Puede quedar NULL si el episodio se reproduce desde Drive
    video_filename VARCHAR(255) NULL,
    video_storage VARCHAR(20) NOT NULL DEFAULT 'local',
    video_drive_file_id VARCHAR(255) NULL,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    UNIQUE KEY unique_episode (
        content_id,
        season_number,
        episode_number
    ),

    KEY idx_episode_content (content_id),
    KEY idx_episode_release_date (release_date),

    CONSTRAINT fk_episode_content
        FOREIGN KEY (content_id)
        REFERENCES content(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS my_list (
    id INT AUTO_INCREMENT PRIMARY KEY,

    profile_id INT NOT NULL,
    content_id INT NOT NULL,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    UNIQUE KEY unique_my_list (profile_id, content_id),

    CONSTRAINT fk_list_profile
        FOREIGN KEY (profile_id)
        REFERENCES profiles(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_list_content
        FOREIGN KEY (content_id)
        REFERENCES content(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS playback_progress (
    id INT AUTO_INCREMENT PRIMARY KEY,

    profile_id INT NOT NULL,
    content_id INT NOT NULL,
    episode_id INT NULL,

    progress_key VARCHAR(64) NOT NULL,

    position_seconds DECIMAL(12,2) NOT NULL DEFAULT 0,
    duration_seconds DECIMAL(12,2) NOT NULL DEFAULT 0,

    completed TINYINT(1) NOT NULL DEFAULT 0,

    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    UNIQUE KEY unique_profile_progress (
        profile_id,
        content_id,
        progress_key
    ),

    KEY idx_progress_profile (profile_id),
    KEY idx_progress_content (content_id),
    KEY idx_progress_episode (episode_id),

    CONSTRAINT fk_progress_profile
        FOREIGN KEY (profile_id)
        REFERENCES profiles(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_progress_content
        FOREIGN KEY (content_id)
        REFERENCES content(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_progress_episode
        FOREIGN KEY (episode_id)
        REFERENCES episodes(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS playback_history (
    id INT AUTO_INCREMENT PRIMARY KEY,

    profile_id INT NOT NULL,
    content_id INT NOT NULL,
    episode_id INT NULL,

    history_key VARCHAR(64) NOT NULL,

    last_position_seconds DECIMAL(12,2) NOT NULL DEFAULT 0,
    duration_seconds DECIMAL(12,2) NOT NULL DEFAULT 0,

    completed TINYINT(1) NOT NULL DEFAULT 0,
    watch_count INT NOT NULL DEFAULT 1,

    last_watched_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    UNIQUE KEY unique_profile_history (
        profile_id,
        content_id,
        history_key
    ),

    KEY idx_history_profile_date (
        profile_id,
        last_watched_at
    ),

    KEY idx_history_content (content_id),
    KEY idx_history_episode (episode_id),

    CONSTRAINT fk_history_profile
        FOREIGN KEY (profile_id)
        REFERENCES profiles(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_history_content
        FOREIGN KEY (content_id)
        REFERENCES content(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_history_episode
        FOREIGN KEY (episode_id)
        REFERENCES episodes(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- =========================================================
-- GÉNEROS
-- =========================================================

CREATE TABLE IF NOT EXISTS genres (
    id INT AUTO_INCREMENT PRIMARY KEY,

    name VARCHAR(80) NOT NULL UNIQUE,
    slug VARCHAR(80) NOT NULL UNIQUE,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS content_genres (
    content_id INT NOT NULL,
    genre_id INT NOT NULL,

    PRIMARY KEY (content_id, genre_id),

    CONSTRAINT fk_content_genre_content
        FOREIGN KEY (content_id)
        REFERENCES content(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_content_genre_genre
        FOREIGN KEY (genre_id)
        REFERENCES genres(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

INSERT IGNORE INTO genres (name, slug) VALUES
('Acción', 'accion'),
('Aventura', 'aventura'),
('Animación', 'animacion'),
('Ciencia ficción', 'ciencia-ficcion'),
('Comedia', 'comedia'),
('Crimen', 'crimen'),
('Documental', 'documental'),
('Drama', 'drama'),
('Fantasía', 'fantasia'),
('Historia', 'historia'),
('Misterio', 'misterio'),
('Romance', 'romance'),
('Suspense', 'suspense'),
('Terror', 'terror');

-- =========================================================
-- VALORACIONES
-- =========================================================

CREATE TABLE IF NOT EXISTS ratings (
    id INT AUTO_INCREMENT PRIMARY KEY,

    profile_id INT NOT NULL,
    content_id INT NOT NULL,

    score TINYINT NOT NULL,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    UNIQUE KEY unique_profile_rating (profile_id, content_id),

    KEY idx_rating_content (content_id),

    CONSTRAINT fk_rating_profile
        FOREIGN KEY (profile_id)
        REFERENCES profiles(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_rating_content
        FOREIGN KEY (content_id)
        REFERENCES content(id)
        ON DELETE CASCADE,

    CONSTRAINT chk_rating_score
        CHECK (score BETWEEN 1 AND 5)
) ENGINE=InnoDB;

-- =========================================================
-- NOTIFICACIONES
-- =========================================================

CREATE TABLE IF NOT EXISTS notifications (
    id INT AUTO_INCREMENT PRIMARY KEY,

    user_id INT NOT NULL,

    title VARCHAR(180) NOT NULL,
    message VARCHAR(500) NOT NULL,

    notification_type VARCHAR(30) NOT NULL DEFAULT 'info',
    action_url VARCHAR(255) NULL,

    is_read TINYINT(1) NOT NULL DEFAULT 0,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    read_at TIMESTAMP NULL DEFAULT NULL,

    KEY idx_notifications_user_unread (
        user_id,
        is_read,
        created_at
    ),

    CONSTRAINT fk_notification_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- =========================================================
-- SUBTÍTULOS WEBVTT
-- =========================================================

CREATE TABLE IF NOT EXISTS subtitle_tracks (
    id INT AUTO_INCREMENT PRIMARY KEY,

    content_id INT NOT NULL,
    episode_id INT NULL,

    language_code VARCHAR(10) NOT NULL,
    language_name VARCHAR(80) NOT NULL,

    filename VARCHAR(255) NOT NULL,
    is_default TINYINT(1) NOT NULL DEFAULT 0,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    KEY idx_subtitles_content (content_id, episode_id),

    CONSTRAINT fk_subtitle_content
        FOREIGN KEY (content_id)
        REFERENCES content(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_subtitle_episode
        FOREIGN KEY (episode_id)
        REFERENCES episodes(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- =========================================================
-- COLECCIONES
-- =========================================================

CREATE TABLE IF NOT EXISTS collections (
    id INT AUTO_INCREMENT PRIMARY KEY,

    title VARCHAR(160) NOT NULL,
    slug VARCHAR(180) NOT NULL UNIQUE,

    description TEXT NULL,
    cover_filename VARCHAR(255) NULL,

    is_visible TINYINT(1) NOT NULL DEFAULT 1,
    is_home_featured TINYINT(1) NOT NULL DEFAULT 0,
    sort_order INT NOT NULL DEFAULT 0,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    KEY idx_collections_visible_order (
        is_visible,
        sort_order
    ),

    KEY idx_collections_home (
        is_home_featured,
        sort_order
    )
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS collection_items (
    collection_id INT NOT NULL,
    content_id INT NOT NULL,

    sort_order INT NOT NULL DEFAULT 0,

    PRIMARY KEY (collection_id, content_id),

    KEY idx_collection_items_order (
        collection_id,
        sort_order
    ),

    CONSTRAINT fk_collection_item_collection
        FOREIGN KEY (collection_id)
        REFERENCES collections(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_collection_item_content
        FOREIGN KEY (content_id)
        REFERENCES content(id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- =========================================================
-- ADMIN
-- =========================================================
-- Después de registrarte desde la web:
--
-- UPDATE users
-- SET role = 'admin'
-- WHERE email = 'tu@email.com';