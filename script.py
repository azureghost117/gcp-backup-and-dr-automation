import functions_framework
import requests
import json
import os
import logging
from google.auth import default
from google.auth.transport.requests import Request

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configuration
MC_ENDPOINT = "https://bmc-981304591036-k5o7gj76-dot-me-central2.backupdr.googleusercontent.com/actifio"
DISKPOOL_ID = "15915"
APPLIANCE_NAME = "backup-management-40458"  # Extract from your output

def get_bearer_token():
    """Generate Bearer token using default credentials"""
    try:
        credentials, project = default()
        credentials.refresh(Request())
        return credentials.token
    except Exception as e:
        logger.error(f"Error getting bearer token: {e}")
        raise

def get_session_id(bearer_token):
    """Get session ID from BackupDR API using the provided curl command format"""
    url = f"{MC_ENDPOINT}/session"
    
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "Content-Type": "application/json"
    }
    
    # Empty JSON body as shown in the curl command
    data = {}
    
    try:
        logger.info(f"Requesting session ID from: {url}")
        response = requests.post(url, headers=headers, json=data)
        response.raise_for_status()
        
        session_data = response.json()
        session_id = session_data.get('session_id')
        
        if not session_id:
            logger.error(f"Session ID not found in response: {session_data}")
            raise ValueError("Session ID not found in API response")
        
        logger.info(f"Successfully obtained session ID: {session_id}")
        return session_id
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error getting session ID: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response body: {e.response.text}")
        raise
    except ValueError as e:
        logger.error(f"Error parsing session ID: {e}")
        raise

def get_application_ids(bearer_token, session_id):
    """Get all application IDs from the vault pool"""
    url = f"{MC_ENDPOINT}/diskpool/{DISKPOOL_ID}/vaultclusters/{APPLIANCE_NAME}"
    
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "backupdr-management-session": f"Actifio {session_id}",
        "Content-Type": "application/json"
    }
    
    params = {
        "jobclass": "1",
        "appsOnly": "true"
    }
    
    try:
        logger.info(f"Fetching application list from: {url}")
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        
        data = response.json()
        applications = []
        
        for item in data.get("items", []):
            app_info = {
                "srcid": item["application"]["srcid"],
                "appname": item["application"]["appname"],
                "hostname": item["host"]["hostname"]
            }
            applications.append(app_info)
        
        logger.info(f"Found {len(applications)} applications")
        return applications
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error getting application IDs: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response body: {e.response.text}")
        raise

def get_backup_images(bearer_token, session_id, app_id):
    """Get backup images for a specific application"""
    url = f"{MC_ENDPOINT}/diskpool/{DISKPOOL_ID}/vaultclusters/{APPLIANCE_NAME}/application"
    
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "backupdr-management-session": f"Actifio {session_id}",
        "Content-Type": "application/json"
    }
    
    params = {
        "appid": app_id,
        "jobclass": "1"
    }
    
    try:
        logger.info(f"Fetching backup images for app {app_id}")
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        
        backup_data = response.json()
        logger.info(f"Successfully retrieved backup images for app {app_id}")
        return backup_data
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error getting backup images for app {app_id}: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
        return None

def import_images(bearer_token, session_id, app_id):
    """Import images for a specific application"""
    url = f"{MC_ENDPOINT}/diskpool/{DISKPOOL_ID}/vaultclusters/{APPLIANCE_NAME}/{app_id}"
    
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "backupdr-management-session": f"Actifio {session_id}",
        "Content-Type": "application/json"
    }
    
    params = {
        "action": "import",
        "owner": "false",
        "nowait": "true",
        "jobclass": "1"
    }
    
    try:
        logger.info(f"Triggering import for app {app_id}")
        response = requests.post(url, headers=headers, params=params)
        response.raise_for_status()
        
        import_result = response.json()
        logger.info(f"Successfully triggered import for app {app_id}")
        return import_result
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error importing images for app {app_id}: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response body: {e.response.text}")
        return None

@functions_framework.http
def backupdr_automation(request):
    """Cloud Function entry point"""
    
    # Set CORS headers for preflight requests
    if request.method == 'OPTIONS':
        headers = {
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': 'GET, POST',
            'Access-Control-Allow-Headers': 'Content-Type',
            'Access-Control-Max-Age': '3600'
        }
        return ('', 204, headers)
    
    headers = {
        'Access-Control-Allow-Origin': '*'
    }
    
    try:
        # Generate fresh tokens
        logger.info("Generating Bearer token...")
        bearer_token = get_bearer_token()
        
        logger.info("Getting session ID...")
        session_id = get_session_id(bearer_token)
        
        if not session_id:
            return (json.dumps({"error": "Failed to get session ID"}), 500, headers)
        
        # Get all applications
        logger.info("Retrieving application list...")
        applications = get_application_ids(bearer_token, session_id)
        
        if not applications:
            return (json.dumps({"error": "No applications found"}), 404, headers)
        
        results = []
        
        # Process each application
        for app in applications:
            app_id = app["srcid"]
            app_name = app["appname"]
            
            logger.info(f"Processing application: {app_name} (ID: {app_id})")
            
            # Get backup images
            backup_images = get_backup_images(bearer_token, session_id, app_id)
            
            # Import images
            import_result = import_images(bearer_token, session_id, app_id)
            
            result = {
                "app_id": app_id,
                "app_name": app_name,
                "backup_images_retrieved": backup_images is not None,
                "import_triggered": import_result is not None,
                "status": "success" if (backup_images is not None and import_result is not None) else "partial_failure"
            }
            
            results.append(result)
            
            logger.info(f"Completed processing for {app_name}")
        
        # Return summary
        summary = {
            "total_applications": len(applications),
            "successful_imports": len([r for r in results if r["status"] == "success"]),
            "results": results
        }
        
        logger.info("BackupDR automation completed successfully")
        return (json.dumps(summary), 200, headers)
        
    except Exception as e:
        logger.error(f"Function execution failed: {e}")
        return (json.dumps({"error": str(e)}), 500, headers)
        
