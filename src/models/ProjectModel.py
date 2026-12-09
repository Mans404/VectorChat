from .BaseDataModel import BaseDataModel
from .db_schemes import Project
from .enums.DataBaseEnum import DataBaseEnum
from sqlalchemy.future import select
from sqlalchemy import func
class ProjectModel(BaseDataModel):

    def __init__(self, db_client: object):
        super().__init__(db_client=db_client)
        self.db_client = db_client

    @classmethod
    async def create_instance(cls, db_client: object):
        instance = cls(db_client)
        return instance




    async def create_project(self, project: Project):
        async with self.db_client() as session:
            async with session.begin():
                session.add(project)
            await session.commit()
            await session.refresh(project)
        return project

    async def get_project_or_create_one(self, project_id: str):
        async with self.db_client() as session:
            async with session.begin():
                query = select(Project).where(Project.project_id == project_id)
                project =  await session.execute(query)
                project = project.scalar_one_or_none()
                if project is None:
                    project = await self.create_project(project=Project(project_id=project_id))
                    return project
                else:
                    return project 
        

    async def get_project(self, project_id: int):
        """The project row, or None. Unlike get_project_or_create_one this never creates one."""
        async with self.db_client() as session:
            query = select(Project).where(Project.project_id == project_id)
            result = await session.execute(query)
            return result.scalar_one_or_none()

    async def get_all_projects(self, page: int=1, page_size: int=10):
         async with self.db_client() as session:
            async with session.begin():
                total_documents = await session.execute(select(func.count()).select_from(Project))
                total_documents = total_documents.scalar()
                total_pages = total_documents // page_size
                if total_documents % page_size > 0:
                    total_pages += 1

                query = select(Project).offset((page-1) * page_size).limit(page_size)
                result = await session.execute(query)
                projects = result.scalars().all()
                return projects, total_pages

        # # count total number of documents
        # total_documents = await self.collection.count_documents({})

        # # calculate total number of pages
        # total_pages = total_documents // page_size
        # if total_documents % page_size > 0:
        #     total_pages += 1

        # cursor = self.collection.find().skip( (page-1) * page_size ).limit(page_size)
        # projects = []
        # async for document in cursor:
        #     projects.append(
        #         Project(**document)
        #     )

        # return projects, total_pages
