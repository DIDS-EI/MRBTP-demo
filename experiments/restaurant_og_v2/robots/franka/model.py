from robots.models import get_model_spec as _get

def get_model_spec():
    return _get('franka')
