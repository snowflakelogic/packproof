from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.models import Role

ORDER = ["design_lead", "brand_manager", "regulatory", "quality", "print_vendor"]


@pytest.mark.parametrize("index", range(5))
def test_order_and_rejection_at_each_stage(index):
    from app.workflow import advance

    uploader, actor = uuid4(), uuid4()
    stage = ORDER[index]
    for role in Role:
        if role.value == stage:
            assert (
                advance(stage, role, actor, uploader, True)
                == (ORDER + ["ready"])[index + 1]
            )
            assert advance(stage, role, actor, uploader, False) == "rejected"
            with pytest.raises(HTTPException) as error:
                advance(stage, role, uploader, uploader, True)
            assert error.value.status_code == 403
        else:
            for approve in (True, False):
                with pytest.raises(HTTPException) as error:
                    advance(stage, role, actor, uploader, approve)
                assert error.value.status_code == 403


@pytest.mark.parametrize("state", ["ready", "rejected", "superseded"])
def test_closed(state):
    from app.workflow import advance

    with pytest.raises(HTTPException) as error:
        advance(state, Role.DESIGN_LEAD, uuid4(), uuid4(), True)
    assert error.value.status_code == 409
