# Overview

## Generating the site

### Twitter Scrape

1. Set the date to scrape in `settings.py`
1. `twitter/twitter_scrape.py`
1. `twitter/write_posts_database.py`
1. `tools/log_authors2.py` and paste that into Twitter Authors doc
1. `twitter/twt_scrape_replies.py`
1. `twitter/write_posts_database.py` (again)
1. `website/gen_thumbnails.py`
1. `download_media.py`
1. `tools/reupload_online.py`
1. `twitter/write_posts_database.py` (again)
1. `youtube/yt_scrape.py`
1. `youtube/yt_parse.py`
1. `website/gen_site.py`


## Other

* `mkdocs serve --livereload`
* `streamlit run viewer_app.py`