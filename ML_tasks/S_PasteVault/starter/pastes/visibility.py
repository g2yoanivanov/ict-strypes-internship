from typing import Literal

Visibility = Literal['PUBLIC', 'UNLISTED', 'PRIVATE']

def may_read(visibility: Visibility, *, is_author: bool, is_expired: bool, direct_link: bool) -> bool:
    """
    Determine if a user may read a paste based on its visibility, whether the user is the author, whether the paste has expired, and whether the user has a direct link to the paste.
    """
    
    if is_expired:
        return False

    if is_author:
        return True
    
    if visibility == 'PUBLIC':
        return True
    
    if visibility == 'UNLISTED':
        return direct_link
    
    if visibility == 'PRIVATE':
        return False
    
    raise ValueError(f'Unknown visibility: {visibility}')
