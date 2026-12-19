# AWS Lambda container image for the API (solver + agent).
# Why a container and not a zip?  OR-Tools + its native libraries are large;
# container images allow up to 10 GB and build the same way on every laptop.
FROM public.ecr.aws/lambda/python:3.12

COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

COPY solver ${LAMBDA_TASK_ROOT}/solver
COPY agent  ${LAMBDA_TASK_ROOT}/agent
COPY api    ${LAMBDA_TASK_ROOT}/api
COPY data/__init__.py data/*.json ${LAMBDA_TASK_ROOT}/data/

# module.function that Lambda calls for every request
CMD ["api.lambda_handler.handler"]
