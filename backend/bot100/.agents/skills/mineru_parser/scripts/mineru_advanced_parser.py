import os
import time
import json
import logging
import requests
import re
from urllib.parse import urljoin, unquote

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

class MinerUAdvancedParser:
    def __init__(self, token):
        self.token = token
        self.base_url = "https://mineru.net/api/v4"
        self.headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.token}"
        }
    
    def download_file(self, url, dest_path):
        """Downloader to fetch original files like pdf/doc/xlsx"""
        try:
            logging.info(f"Downloading attachment: {url} -> {dest_path}")
            res = requests.get(url, stream=True, timeout=30)
            res.raise_for_status()
            
            # Auto-detect invalid empty files
            content_length = int(res.headers.get("Content-Length", -1))
            
            with open(dest_path, "wb") as f:
                downloaded_size = 0
                for chunk in res.iter_content(chunk_size=8192):
                    f.write(chunk)
                    downloaded_size += len(chunk)

            if downloaded_size == 0 or (content_length > 0 and downloaded_size < content_length):
                raise Exception("Downloaded file is empty or corrupted.")
            
            logging.info(f"Download complete: {dest_path}")
            return True
        except Exception as e:
            logging.error(f"Failed to download attachment {url}: {e}")
            return False

    def extract_from_url(self, target_url, model_version="MinerU-HTML"):
        """Submits an extraction task for a direct URL"""
        logging.info(f"Submitting extraction task for URL: {target_url} using {model_version}")
        url = f"{self.base_url}/extract/task"
        data = {
            "url": target_url,
            "model_version": model_version
        }
        res = requests.post(url, headers=self.headers, json=data)
        if res.status_code != 200:
            logging.error(f"Failed to submit task: {res.text}")
            return None
        
        result = res.json()
        if result.get("code") != 0:
            logging.error(f"Error submitted task: {result.get('msg')}")
            return None
            
        task_id = result["data"]["task_id"]
        logging.info(f"Task submitted successfully, ID: {task_id}. Polling for result...")
        return self._poll_result(task_id)

    def extract_from_local_file(self, file_path, model_version="vlm"):
        """Uploads a local file and gets the markdown conversion via batch."""
        logging.info(f"Uploading local file for extraction: {file_path} using {model_version}")
        file_name = os.path.basename(file_path)
        url = f"{self.base_url}/file-urls/batch"
        data = {
            "files": [{"name": file_name, "data_id": "auto"}],
            "model_version": model_version
        }
        res = requests.post(url, headers=self.headers, json=data)
        if res.status_code != 200:
            logging.error(f"Failed to request upload URL: {res.text}")
            return None
        
        result = res.json()
        if result.get("code") != 0:
            logging.error(f"Error requesting upload URL: {result.get('msg')}")
            return None
            
        batch_id = result["data"]["batch_id"]
        put_url = result["data"]["file_urls"][0]
        
        with open(file_path, "rb") as f:
            upload_res = requests.put(put_url, data=f)
            
        if upload_res.status_code != 200:
            logging.error(f"Failed to PUT file: HTTP {upload_res.status_code}")
            return None
            
        logging.info(f"File uploaded. Batch ID: {batch_id}. Polling for result...")
        return self._poll_batch_result(batch_id, file_name)

    def _poll_result(self, task_id, timeout=60, interval=5):
        url = f"{self.base_url}/extract/task/{task_id}"
        start = time.time()
        while time.time() - start < timeout:
            res = requests.get(url, headers=self.headers)
            result = res.json()
            if result.get("code") != 0:
                logging.error(f"Polling error: {result}")
                time.sleep(interval)
                continue
                
            state = result["data"].get("state", "unknown")
            if state == "done":
                logging.info(f"Task {task_id} done.")
                return result["data"]
            elif state == "failed":
                logging.error(f"Task {task_id} failed: {result['data'].get('err_msg')}")
                return None
                
            logging.info(f"Task {task_id} state: {state}")
            time.sleep(interval)
        logging.error("Polling timeout")
        return None

    def _poll_batch_result(self, batch_id, file_name, timeout=600, interval=5):
        url = f"{self.base_url}/extract-results/batch/{batch_id}"
        start = time.time()
        while time.time() - start < timeout:
            res = requests.get(url, headers=self.headers)
            result = res.json()
            if result.get("code") != 0:
                time.sleep(interval)
                continue
                
            tasks = result["data"].get("extract_result", [])
            for task in tasks:
                if task["file_name"] == file_name:
                    state = task.get("state")
                    if state == "done":
                        logging.info(f"Batch task {batch_id} done.")
                        return task
                    elif state == "failed":
                        logging.error(f"Batch task failed: {task.get('err_msg')}")
                        return None
                    logging.info(f"Batch task state: {state}")
                    break
            time.sleep(interval)
        return None

    def download_zip_and_extract_md(self, zip_url, output_dir, base_name):
        import zipfile
        import shutil
        import io
        logging.info(f"Downloading result zip from {zip_url}")
        res = requests.get(zip_url)
        zip_content = io.BytesIO(res.content)
        
        extracted_md_path = None
        os.makedirs(output_dir, exist_ok=True)
        with zipfile.ZipFile(zip_content, "r") as zip_ref:
            # MinerU usually outputs full.md or similar inside
            for info in zip_ref.infolist():
                if info.filename.endswith(".md"):
                    extracted_path = zip_ref.extract(info, output_dir)
                    final_path = os.path.join(output_dir, f"{base_name}.md")
                    shutil.move(extracted_path, final_path)
                    extracted_md_path = final_path
                    continue
                # Could also extract images
                zip_ref.extract(info, output_dir) # extract everything (images, etc.) into output dir
        return extracted_md_path

    def process_attachments(self, md_content, base_url, target_dir):
        """Finds links to attachments (pdf, doc, xlsx), downloads them, and orchestrates secondary parsing"""
        attachment_dir = os.path.join(target_dir, "attachments")
        import urllib.parse
        
        # Regex to find links matching documents. e.g. [title](url) 
        # Typically looks for .pdf, .doc, .docx, .xls, .xlsx, .zip extensions at the end of the URL or similar
        link_regex = r"\[.*?\]\((.*?)\)"
        found_links = re.findall(link_regex, md_content)
        
        valid_exts = ['.pdf', '.doc', '.docx', '.xls', '.xlsx']
        processed = []
        for url in found_links:
            parsed = urllib.parse.urlparse(url)
            path = parsed.path
            ext = os.path.splitext(path)[1].lower()
            if ext in valid_exts or any(kw in unquote(url).lower() for kw in ['pdf', 'doc', 'xls']):
                # Resolve relative URL
                absolute_url = urljoin(base_url, url)
                file_name = unquote(os.path.basename(path))
                if not file_name or "." not in file_name:
                    file_name = "attachment" + ext if ext else "attachment.pdf"
                    
                os.makedirs(attachment_dir, exist_ok=True)
                dest_path = os.path.join(attachment_dir, file_name)
                
                # Download original file
                if self.download_file(absolute_url, dest_path):
                    logging.info(f"Submitting downloaded physics attachment for MinerU secondary markdown normalization: {dest_path}")
                    # Secondary Parsing
                    res = self.extract_from_local_file(dest_path, model_version="vlm")
                    if res and res.get("full_zip_url"):
                        self.download_zip_and_extract_md(
                            res["full_zip_url"], 
                            os.path.join(attachment_dir, file_name + "_parsed"),
                            file_name + "_markdown"
                        )
                    processed.append(dest_path)
                else:
                    logging.warning(f"Failed handling attachment {absolute_url}, logging for review.")
                    
        return processed
