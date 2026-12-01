CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY NOT NULL,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    form TEXT NOT NULL,
    active_ingredient TEXT NOT NULL,
    launch_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id TEXT PRIMARY KEY NOT NULL,
    product_id TEXT NOT NULL REFERENCES products (product_id),
    campaign_name TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    budget_eur INTEGER CHECK (budget_eur >= 0),
    target_age TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS posts (
    post_id TEXT PRIMARY KEY NOT NULL,
    campaign_id TEXT NOT NULL REFERENCES campaigns (campaign_id),
    platform TEXT NOT NULL,
    published_at TEXT NOT NULL,
    impressions INTEGER CHECK (impressions >= 0),
    likes INTEGER CHECK (likes >= 0)
);

CREATE TABLE IF NOT EXISTS comments (
    comment_id TEXT PRIMARY KEY NOT NULL,
    source_post_id TEXT NOT NULL,
    post_id TEXT REFERENCES posts (post_id),
    author_handle TEXT NOT NULL,
    created_at TEXT NOT NULL,
    edited_at TEXT,
    original_text TEXT NOT NULL,
    comment_text TEXT NOT NULL,
    likes INTEGER CHECK (likes >= 0),
    CHECK (post_id IS NULL OR post_id = source_post_id)
);
