from firebase_functions import https_fn, options
from app import create_app

flask_app = create_app()

@https_fn.on_request(
    region="southamerica-east1", # <-- O COMANDO DE MUDANÇA GEOGRÁFICA
    memory=options.MemoryOption.MB_512, 
    # min_instances=1, # (Mantenha apenas se escolheu a Opção 1 de performance paga)
    concurrency=80 
)
def finflow(req: https_fn.Request) -> https_fn.Response:
    with flask_app.request_context(req.environ):
        return flask_app.full_dispatch_request()