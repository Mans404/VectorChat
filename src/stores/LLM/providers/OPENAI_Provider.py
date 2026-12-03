from ..LLM_Interface import LLM_Interface
from ..LLM_Enums import LLM_Enums, OpenAI_Enums
from openai import OpenAI
import logging
from typing import Union, List
class OPENAI_Provider(LLM_Interface):

    def __init__(self, api_key: str,
                    api_url : str = None,
                    default_input_max_tokens: int = 1000,
                    default_output_max_tokens: int = 200,
                    default_temperature: float = 0.7,model_name: str = None):
        
        self.api_key = api_key
        self.api_url = api_url
        self.default_input_max_tokens = default_input_max_tokens
        self.default_output_max_tokens = default_output_max_tokens
        self.default_temperature = default_temperature

        self.generation_model_name = None
        self.embedding_model_name = None
        self.embedding_size = None


        self.client = OpenAI(api_key=self.api_key, base_url=self.api_url)
        self.enums = OpenAI_Enums
        self.logger = logging.getLogger(__name__)

    def set_generation_model(self, model_name: str):
        self.generation_model_name = model_name

    def set_embedding_model(self, model_name: str, embedding_size: int):
        self.embedding_model_name = model_name
        self.embedding_size = embedding_size
    # I have a question for this code.
    def process_text(self, text: str) -> str:
        return text[0:self.default_input_max_tokens].strip()
    async def generate_text(self, prompt: str, max_out_tokens: int = None,
                        chat_history: list = None,
                        temperature: float = None,
                         ) -> str:
        #if it is embedding model.
        if not self.client:
            self.logger.error("OpenAI client was not set")
            return None
        
        if not self.generation_model_name:
            self.logger.error("Generation model for OpenAI was not set")
            return None
        
        chat_history = list(chat_history) if chat_history else []
        max_out_tokens = max_out_tokens if max_out_tokens is not None else self.default_output_max_tokens
        temperature = temperature if temperature is not None else self.default_temperature
    
        chat_history.append(
            self.construct_prompt(prompt = prompt, role = OpenAI_Enums.USER.value)
        )
    
        response = self.client.chat.completions.create(
            model = self.generation_model_name,
            messages = chat_history,
            max_tokens = max_out_tokens,
            temperature = temperature
        )
    
        if not response.choices[0].message.content: # check if the response is empty or not.
            self.logger.error("Error while generating text with OpenAI model")
            return None
        return response.choices[0].message.content

    
    def embed_text(self, text: Union[str, List[str]], document_type: str = None) -> List[float]:
        if not self.client:
            self.logger.error("OpenAI client was not set")
            return None

        if not self.embedding_model_name:
            self.logger.error("Embedding model for OpenAI was not set")
            return None

        # Normalize: wrap a single string into a list
        if isinstance(text, str):
            text = [text]

        response = self.client.embeddings.create(
            model=self.embedding_model_name,
            input=text
        )

        if not response or len(response.data) == 0:
            self.logger.error("Error while embedding OpenAI model")
            return None
        
        return [embedding for embedding in response.data[0].embedding]
    
    def embed_batch(self, texts: List[str], document_type: str = None) -> List[List[float]]:
        """Embed many texts in one API call. Returns one vector per input, in order."""
        if not self.client or not self.embedding_model_name:
            self.logger.error("OpenAI embedding client/model was not set")
            return None
        response = self.client.embeddings.create(model=self.embedding_model_name, input=texts)
        if not response or len(response.data) != len(texts):
            self.logger.error("Error while embedding batch with OpenAI model")
            return None
        data = sorted(response.data, key=lambda d: d.index)
        return [list(d.embedding) for d in data]

    def construct_prompt(self, prompt: str, role: str) -> dict:
        return {
            "role" : role,
            "content" : prompt,
        }