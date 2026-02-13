"""
Business logic for image processing and ML model management.
"""
import base64
import requests
from PIL import Image
from io import BytesIO
from typing import Optional, Dict, Any, Tuple
import torch
from torchvision import models, transforms
import json
from app.core.config import settings
from app.core.utils import logger, get_image_hash, validate_image_format


# Global model instance (loaded once per worker)
_model = None
_model_lock = False


def load_model():
    """
    Load pre-trained image classification model.
    This is called once when the worker starts.
    
    Returns:
        Loaded model and class labels
    """
    global _model, _model_lock
    
    if _model is not None:
        return _model
    
    if _model_lock:
        # Another thread is loading
        import time
        while _model_lock and _model is None:
            time.sleep(0.1)
        return _model
    
    _model_lock = True
    
    try:
        logger.info(f"Loading model: {settings.MODEL_NAME}")
        
        if settings.MODEL_NAME == "mobilenet":
            # Load MobileNetV2 pre-trained on ImageNet
            model = models.mobilenet_v2(pretrained=True)
            model.eval()
            
            # Load ImageNet class labels
            class_labels = _load_imagenet_labels()
            
            _model = {
                "model": model,
                "labels": class_labels,
                "transform": _get_transform()
            }
            
            logger.info("MobileNetV2 model loaded successfully")
        
        elif settings.MODEL_NAME == "resnet50":
            # Load ResNet50 pre-trained on ImageNet
            model = models.resnet50(pretrained=True)
            model.eval()
            
            # Load ImageNet class labels
            class_labels = _load_imagenet_labels()
            
            _model = {
                "model": model,
                "labels": class_labels,
                "transform": _get_transform()
            }
            
            logger.info("ResNet50 model loaded successfully")
        
        else:
            raise ValueError(f"Unsupported model: {settings.MODEL_NAME}")
        
        return _model
    
    except Exception as e:
        logger.error(f"Error loading model: {str(e)}")
        _model_lock = False
        raise
    finally:
        _model_lock = False


def _get_transform():
    """Get image preprocessing transform for the model."""
    return transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(224),
        transforms.ToTensor(),
        transforms.Normalize(
            mean=[0.485, 0.456, 0.406],
            std=[0.229, 0.224, 0.225]
        )
    ])


def _load_imagenet_labels() -> Dict[int, str]:
    """
    Load ImageNet class labels.
    
    Returns:
        Dictionary mapping class indices to labels
    """
    # Try to load labels from URL, fallback to basic labels
    try:
        import urllib.request
        url = "https://raw.githubusercontent.com/anishathalye/imagenet-simple-labels/master/imagenet-simple-labels.json"
        with urllib.request.urlopen(url, timeout=5) as response:
            import json
            labels_list = json.loads(response.read().decode())
            logger.info(f"Loaded {len(labels_list)} ImageNet labels from URL")
            return {i: label for i, label in enumerate(labels_list)}
    except Exception as e:
        logger.warning(f"Could not load labels from URL: {e}, using fallback")
        
    # Fallback: key common categories
    common_labels = {
        # Fish & Marine life
        0: "tench", 1: "goldfish", 2: "great_white_shark", 3: "tiger_shark",
        # Dogs (151-268)
        151: "chihuahua", 152: "japanese_spaniel", 207: "golden_retriever",
        208: "labrador_retriever", 209: "german_shepherd",
        # Cats (281-294)
        281: "tabby_cat", 282: "tiger_cat", 283: "persian_cat", 
        284: "siamese_cat", 285: "egyptian_cat", 286: "cougar", 287: "lynx",
        288: "leopard", 289: "snow_leopard", 290: "jaguar", 291: "lion",
        292: "tiger", 293: "cheetah",
        # Bears & Pandas (294-298)
        294: "brown_bear", 295: "american_black_bear", 296: "ice_bear",
        297: "sloth_bear", 388: "giant_panda", 387: "lesser_panda",
        # Primates (365-382)
        365: "orangutan", 366: "gorilla", 367: "chimpanzee",
        # Elephants
        385: "indian_elephant", 386: "african_elephant",
        # Objects
        404: "airliner", 405: "airship", 468: "broom", 525: "desktop_computer",
        569: "half_track", 609: "jeep", 717: "pickup", 734: "police_van",
        751: "racer", 779: "school_bus", 829: "streetcar", 867: "tow_truck",
        # Nature/Food
        947: "strawberry", 948: "orange", 949: "lemon", 950: "fig",
        951: "pineapple", 952: "banana", 974: "cliff", 975: "geyser", 980: "volcano",
    }
    
    # Fill in all 1000 classes with fallback labels
    all_labels = {}
    for i in range(1000):
        if i in common_labels:
            all_labels[i] = common_labels[i]
        else:
            # Use descriptive fallback based on index ranges
            if 151 <= i <= 268:  # Dogs
                all_labels[i] = f"dog_breed_{i}"
            elif 281 <= i <= 294:  # Cats and wild cats
                all_labels[i] = f"cat_species_{i}"
            elif 404 <= i <= 900:  # Objects
                all_labels[i] = f"object_{i}"
            else:
                all_labels[i] = f"class_{i}"
    
    logger.info(f"Using fallback labels for {len(all_labels)} classes")
    return all_labels


def load_image_from_request(image_data: Optional[str], image_url: Optional[str]) -> Tuple[Image.Image, bytes]:
    """
    Load image from either base64 data or URL.
    
    Args:
        image_data: Base64 encoded image string
        image_url: URL to download image from
    
    Returns:
        Tuple of (PIL Image object, raw image bytes)
    
    Raises:
        ValueError: If image cannot be loaded or is invalid
    """
    try:
        if image_data:
            # Decode base64 image
            image_bytes = base64.b64decode(image_data)
            image = Image.open(BytesIO(image_bytes))
        elif image_url:
            # Download image from URL
            response = requests.get(image_url, timeout=10)
            response.raise_for_status()
            
            # Check content type
            content_type = response.headers.get('content-type', '')
            if not content_type.startswith('image/'):
                raise ValueError(f"URL does not point to an image. Content-Type: {content_type}")
            
            image_bytes = response.content
            image = Image.open(BytesIO(image_bytes))
        else:
            raise ValueError("Either image_data or image_url must be provided")
        
        # Validate image format
        if image.format not in settings.ALLOWED_IMAGE_FORMATS:
            raise ValueError(
                f"Image format {image.format} not allowed. "
                f"Allowed formats: {', '.join(settings.ALLOWED_IMAGE_FORMATS)}"
            )
        
        # Check image size
        max_size_bytes = settings.MAX_IMAGE_SIZE_MB * 1024 * 1024
        if len(image_bytes) > max_size_bytes:
            raise ValueError(
                f"Image size exceeds maximum of {settings.MAX_IMAGE_SIZE_MB}MB"
            )
        
        # Convert to RGB if needed
        if image.mode != 'RGB':
            image = image.convert('RGB')
        
        logger.info(f"Image loaded successfully: {image.size}, format: {image.format}")
        return image, image_bytes
    
    except requests.RequestException as e:
        logger.error(f"Error downloading image from URL: {str(e)}")
        raise ValueError(f"Failed to download image: {str(e)}")
    except Exception as e:
        logger.error(f"Error loading image: {str(e)}")
        raise ValueError(f"Invalid image data: {str(e)}")


def classify_image(image: Image.Image) -> Dict[str, Any]:
    """
    Classify an image using the loaded model.
    
    Args:
        image: PIL Image object
    
    Returns:
        Dictionary with 'label' and 'confidence' keys
    
    Raises:
        RuntimeError: If model is not loaded or classification fails
    """
    try:
        model_data = load_model()
        model = model_data["model"]
        labels = model_data["labels"]
        transform = model_data["transform"]
        
        # Preprocess image
        input_tensor = transform(image).unsqueeze(0)
        
        # Run inference
        with torch.no_grad():
            output = model(input_tensor)
        
        # Get prediction
        probabilities = torch.nn.functional.softmax(output[0], dim=0)
        top_prob, top_class = torch.max(probabilities, dim=0)
        
        label = labels.get(top_class.item(), f"class_{top_class.item()}")
        confidence = top_prob.item()
        
        logger.info(f"Classification result: {label} (confidence: {confidence:.4f})")
        
        return {
            "label": label,
            "confidence": float(confidence)
        }
    
    except Exception as e:
        logger.error(f"Error during image classification: {str(e)}")
        raise RuntimeError(f"Classification failed: {str(e)}")


def get_image_hash_from_bytes(image_bytes: bytes) -> str:
    """
    Generate hash for image bytes to use as cache key.
    
    Args:
        image_bytes: Raw image bytes
    
    Returns:
        SHA-256 hash string
    """
    return get_image_hash(image_bytes)
